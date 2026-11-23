"""Read-only T04 localization plus RAG over already guarded/redacted evidence.

Do not index the raw filesystem with IncrementalIndexer.index_repo here: all
content must first pass the repository tools' boundary and redaction checks.
"""

import re
from pathlib import Path

from langgraph.errors import GraphBubbleUp

from agent_system.core.contracts import ContextSource, GatherContextInput, ReadFileInput
from agent_system.core.trace import TraceRecorder
from agent_system.skills import SkillLoader, SkillScopedRegistry, render_skill_prompt_block
from agent_system.subagents.issue_agent.skills.bug_fix import bug_fix_context
from agent_system.subagents.issue_agent.tools.registry import default_registry
from agent_system.subagents.issue_agent.tracing import TracingRegistry
from agent_system.subagents.rag_agent.chunking import ASTChunker, CodeChunk
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer
from agent_system.subagents.rag_agent.retrieval import HybridRetriever

from .contracts import BugFixRequest, LocatedContext, SourceLookup
from .patches import is_test_path


def numbered_excerpts(sources: list[ContextSource], limit: int) -> tuple[str, list[ContextSource]]:
    """Keep model line coordinates and host validation on the same complete lines."""
    blocks, visible = [], []
    for source in sources:
        if not source.line_number or not source.file_path:
            continue
        header = f"{source.file_path}:L{source.line_number}"
        remaining = limit - len(header) - 2
        lines, numbered = [], []
        for number, line in enumerate(source.content.splitlines(), source.line_number):
            entry = f"{number} | {line}"
            if len(entry) + 1 > remaining:
                break
            lines.append(line)
            numbered.append(entry)
            remaining -= len(entry) + 1
        if numbered:
            blocks.append(header + "\n" + "\n".join(numbered))
            visible.append(source.model_copy(update={"content": "\n".join(lines)}))
            limit = remaining
    return "\n\n".join(blocks), visible


def lookup_sources(context: LocatedContext, lookup: SourceLookup) -> list[ContextSource]:
    """Read bounded windows from the already guarded snapshot only."""
    excerpts = []
    for path in dict.fromkeys(lookup.inspect_files):
        if path not in context.indexed_files:
            raise ValueError(f"Choose an indexed file from known_files: {path}")
        lines = context.indexed_files[path].splitlines()
        terms = [term.casefold() for term in lookup.search_terms if term.strip()]
        matches = sorted(
            range(len(lines)),
            key=lambda i: -sum(term in lines[i].casefold() for term in terms),
        )
        ranges = []
        for i in matches:
            if ranges and not any(t in lines[i].casefold() for t in terms):
                break
            start, end = max(0, i - 10), min(len(lines), i + 22)
            if any(start < right and left < end for left, right in ranges):
                continue
            ranges.append((start, end))
            excerpts.append(ContextSource(
                tool_name="read_file", file_path=path, line_number=start + 1,
                content="\n".join(lines[start:end]), relevance_note=f"{path}:L{start + 1}-L{end}",
            ))
            if len(ranges) == 3:
                break
    return excerpts


def public_test_symbols(failed_tests, files) -> dict[str, set[str]]:
    """Match pytest or JUnit node ids to exact symbols in the public inventory."""
    requests = {}
    test_paths = {path for path in files if is_test_path(path) and path.endswith(".py")}
    for node in failed_tests:
        parts = node.partition("[")[0].split("::")
        if len(parts) < 2 or not parts[-1].isidentifier():
            continue
        module = parts[0]
        if module in test_paths:
            path, symbol = module, ".".join(parts[1:])
        else:
            match = next((p for p in sorted(test_paths, key=len, reverse=True)
                          if module == p[:-3].replace("/", ".")
                          or module.startswith(p[:-3].replace("/", ".") + ".")), None)
            if match is None:
                continue
            path = match
            cls = module[len(path[:-3]) + 1:]
            symbol = ".".join(filter(None, (cls, parts[-1])))
        requests.setdefault(path, set()).add(symbol)
        if sum(map(len, requests.values())) >= 3:
            break
    return requests


class RepositoryContext:
    def __init__(self, *, registry=None, skills_root: Path | None = None):
        self.registry = registry if registry is not None else default_registry
        self.loader = SkillLoader(skills_root)

    def locate(self, request: BugFixRequest, trace: TraceRecorder, *, failed_tests=(), frames=()) -> LocatedContext:
        bound = self.registry.for_workspace(request.issue.repo_path, run_id=trace.run_id)
        skill = self.loader.load("bug-fix", registry=bound, agent_role="read_only")
        scoped = SkillScopedRegistry.from_skill(
            TracingRegistry(bound, trace), skill, agent_role="read_only",
        )
        trace.add("skill_start", skill=skill.name, version=skill.version, run_id=trace.run_id)
        index = IncrementalIndexer()
        indexed_files = {}
        truncated_files = set()
        try:
            gathered = bug_fix_context(
                GatherContextInput(**request.issue.model_dump(exclude={"request_id"})), scoped,
            )
            test_symbols = public_test_symbols(failed_tests, gathered.files_found)
            test_sources = []
            # T04 wraps read excerpts in prose without line_number metadata. Read a
            # bounded subset through the SAME guarded tools to build accurate chunks;
            # do not infer source line ranges by counting those prose wrapper lines.
            observed = list(dict.fromkeys(
                source.file_path for source in gathered.sources if source.file_path
            ))
            # A symptom in a facade often lives in a lower-level module. Index a
            # bounded source inventory, not just the first search-hit filenames.
            paths = list(dict.fromkeys([
                *[p for p in observed if not is_test_path(p)],
                *test_symbols,
                *[p for p in gathered.files_found if p.endswith(".py") and not is_test_path(p)],
                *[p for p in observed if is_test_path(p)],
            ]))[:32]
            remaining_chars = 300_000
            for path in paths:
                if remaining_chars <= 0:
                    break
                read = scoped.call("read_file", ReadFileInput(
                    repo_path=request.issue.repo_path, file_path=path,
                    max_chars=min(80000 if path in test_symbols else 40000, remaining_chars),
                ))
                if not read.success or not read.content or read.end_line < 1:
                    continue
                remaining_chars -= len(read.content)
                if read.truncated:
                    truncated_files.add(path)
                if read.truncated and not read.content.endswith("\n"):
                    read.content = read.content.rpartition("\n")[0]
                indexed_files[path] = read.content
                chunks = (
                    ASTChunker().chunk_python(read.content, path) if path.endswith(".py")
                    else [CodeChunk(
                        chunk_id=f"bugfix:{path}", file_path=path, symbol_name=Path(path).stem,
                        start_line=read.start_line, end_line=read.end_line,
                        chunk_type="module", content=read.content,
                    )]
                )
                for chunk in chunks:
                    if chunk.chunk_type == "function" and chunk.symbol_name in test_symbols.get(path, ()):
                        test_sources.append(ContextSource(
                            tool_name="read_file", file_path=path, line_number=chunk.start_line,
                            content=chunk.content, relevance_note=chunk.citation,
                        ))
                # Redaction can make Python unparseable. Preserve exact lines in
                # bounded windows rather than ranking one enormous fallback file.
                bounded = []
                lines = read.content.splitlines(keepends=True)
                for chunk in chunks:
                    if len(chunk.content) <= 6000 and chunk.chunk_type != "module":
                        bounded.append(chunk)
                        continue
                    for start in range(chunk.start_line - 1, chunk.end_line, 60):
                        end = min(start + 70, chunk.end_line)
                        bounded.append(CodeChunk(
                            chunk_id=f"bugfix:{path}:{start}:{end}", file_path=path,
                            symbol_name=Path(path).stem, start_line=start + 1, end_line=end,
                            chunk_type="module", content="".join(lines[start:end]),
                        ))
                for chunk in bounded:
                    index.vector_index.add_chunk(chunk)
        except GraphBubbleUp:
            raise
        except Exception:
            trace.add("skill_end", skill=skill.name, version=skill.version, success=False)
            raise
        trace.add("skill_end", skill=skill.name, version=skill.version, success=True)
        query = "\n".join(filter(None, (
            request.issue.title, request.issue.description, request.issue.clarified_text,
        )))
        calls = set(re.findall(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(", query))
        # Product code gets first choice over test examples, benchmark wrappers,
        # and larger chunks that repeat definitions we already selected.
        def auxiliary(chunk):
            return is_test_path(chunk.file_path) or bool(
                {"examples", "benchmarks", "docs"} & set(Path(chunk.file_path).parts)
            )

        exact = [chunk for chunk in index.all_chunks() if chunk.chunk_type == "function"
                 and (chunk.symbol_name in calls or chunk.symbol_name.split(".")[-1] in calls)]
        exact.sort(key=lambda c: (auxiliary(c), c.symbol_name not in calls, c.file_path, c.start_line))
        hits = HybridRetriever(index).retrieve(query, top_k=60)
        # Emphasize distinctive names in the title (options, helpers, literals).
        title_terms = {t.lower() for t in re.findall(r"\b[A-Za-z_]\w*\b", request.issue.title)
                       if "_" in t or (t.isupper() and len(t) >= 3)}
        hits.sort(key=lambda h: (
            auxiliary(h.chunk),
            -(h.score + 0.18 * sum(t in h.chunk.content.lower() for t in title_terms)),
            h.chunk.file_path, h.chunk.start_line,
        ))
        exception_sites = []
        chunks = index.all_chunks()
        for frame in reversed(frames):
            path, _, number = frame.rpartition(":L")
            if not number.isdecimal() or is_test_path(path):
                continue
            matches = [c for c in chunks if c.file_path == path and c.start_line <= int(number) <= c.end_line]
            if matches:
                exception_sites.append(min(matches, key=lambda c: (c.chunk_type != "function", c.end_line - c.start_line)))
        selected = []
        for chunk in [*exception_sites, *(c for c in exact if not auxiliary(c)), *(h.chunk for h in hits)]:
            if any(c.file_path == chunk.file_path
                   and max(c.start_line, chunk.start_line) <= min(c.end_line, chunk.end_line)
                   for c in selected):
                continue
            selected.append(chunk)
            if len(selected) == 7:
                break
        trace.add("bugfix_retrieval", citations=[c.citation for c in selected])
        return LocatedContext(
            summary="Retrieved evidence:\n" + "\n".join(
                f"{c.citation}\n{c.content}" for c in selected
            ),
            sources=[ContextSource(
                tool_name="read_file", file_path=c.file_path,
                line_number=c.start_line, content=c.content,
                relevance_note=c.citation,
            ) for c in selected], files=gathered.files_found,
            skill_prompt=render_skill_prompt_block(skill), indexed_files=indexed_files,
            truncated_files=truncated_files, public_tests=test_sources,
        )
