"""Read-only T04 localization plus RAG over already guarded/redacted evidence.

Do not index the raw filesystem with IncrementalIndexer.index_repo here: all
content must first pass the repository tools' boundary and redaction checks.
"""

import ast
from collections import Counter
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path
from textwrap import dedent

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


def import_evidence(context: LocatedContext, names: list[str]) -> list[ContextSource]:
    """Show actual import anchors only in observed modules using the missing names."""
    if not names:
        return []
    evidence = []
    for path in dict.fromkeys(s.file_path for s in context.sources):
        if not path or not path.endswith(".py") or is_test_path(path):
            continue
        text = context.indexed_files.get(path, "")
        try:
            module = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            continue
        if not any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in names
                   for n in ast.walk(module)):
            continue
        lines = text.splitlines()
        for node in module.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node.end_lineno == node.lineno:
                evidence.append(ContextSource(
                    tool_name="read_file", file_path=path, line_number=node.lineno,
                    content=lines[node.lineno - 1], relevance_note="module import",
                ))
                if len(evidence) >= 12:
                    return evidence
    return evidence


def import_example(sources: list[ContextSource], path: str, name: str) -> dict | None:
    """Suggest an observed anchor. Only an explicit model edit can apply it."""
    if name not in sys.stdlib_module_names or name.startswith("_"):
        return None
    for source in sources:
        if (source.file_path == path and source.relevance_note == "module import"
                and source.content.startswith("import ") and source.line_number
                and "[REDACTED]" not in source.content):
            return {"path": path, "start_line": source.line_number, "after": [source.content, f"import {name}"]}
    return None


def lookup_sources(context: LocatedContext, lookup: SourceLookup) -> list[ContextSource]:
    """Read bounded windows from the already guarded snapshot only."""
    excerpts = []
    for path in dict.fromkeys(lookup.inspect_files):
        if path not in context.indexed_files:
            raise ValueError(f"Choose an indexed file from known_files: {path}")
        lines = context.indexed_files[path].splitlines()
        terms = [term.casefold() for term in lookup.search_terms if term.strip()]
        symbols = ASTChunker().chunk_python(context.indexed_files[path], path) if path.endswith(".py") else []
        definitions = [c for c in symbols if c.chunk_type in {"function", "class"} and len(c.content) <= 6000]
        matches = sorted(range(len(lines)), key=lambda i: -sum(t in lines[i].casefold() for t in terms))
        named = [c for c in definitions if {c.symbol_name.casefold(), c.symbol_name.split(".")[-1].casefold()}
                 .intersection(terms)]
        ranges = [(c.start_line - 1, c.end_line) for c in named[:3]]
        for i in matches:
            if len(ranges) >= 3 or (ranges and not any(t in lines[i].casefold() for t in terms)):
                break
            containing = [c for c in definitions if c.chunk_type == "function" and c.start_line <= i + 1 <= c.end_line]
            if containing:
                method = min(containing, key=lambda c: c.end_line - c.start_line)
                start, end = method.start_line - 1, method.end_line
            else:
                start, end = max(0, i - 10), min(len(lines), i + 22)
            if not any(start < right and left < end for left, right in ranges):
                ranges.append((start, end))
        for start, end in ranges:
            excerpts.append(ContextSource(
                tool_name="read_file", file_path=path, line_number=start + 1,
                content="\n".join(lines[start:end]), relevance_note=f"{path}:L{start + 1}-L{end}",
            ))
    return excerpts


def _replace_expression(line: str, node: ast.expr, replacement: str) -> str:
    # AST columns are UTF-8 byte offsets, including in source containing non-ASCII.
    data = line.encode()
    return (data[:node.col_offset] + replacement.encode() + data[node.end_col_offset:]).decode()


def option_references(query: str, indexed_files: dict[str, str]) -> list[ContextSource]:
    """Find option reads and forwarding sites using only code in the guarded index."""
    names = set(re.findall(r"\b([a-zA-Z_]\w*)\s*=(?!=)", query))
    if not names:
        return []
    found = {}
    for path, content in indexed_files.items():
        if is_test_path(path) or not path.endswith(".py") or {"benchmarks", "examples", "docs"} & set(Path(path).parts):
            continue
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        lines = content.splitlines()
        # Infer a mapping name only from exact public option reads in this file.
        mappings: dict[str, set[str]] = {}
        for call in ast.walk(tree):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "get" and isinstance(call.func.value, ast.Name)
                    and call.args and isinstance(call.args[0], ast.Constant)
                    and call.args[0].value in names):
                mappings.setdefault(call.args[0].value, set()).add(call.func.value.id)
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for node in ast.walk(tree):
            candidate = ""
            if isinstance(node, ast.keyword) and node.arg in names:
                key = node.arg
                rank = 1 if isinstance(node.value, ast.Constant) else 3
                if rank == 1 and len(mappings.get(key, ())) == 1 and node.lineno == node.value.end_lineno:
                    mapping = next(iter(mappings[key]))
                    enclosing = [f for f in functions if f.lineno <= node.lineno <= f.end_lineno]
                    if enclosing:
                        scope = min(enclosing, key=lambda f: f.end_lineno - f.lineno)
                        params = [*scope.args.posonlyargs, *scope.args.args, *scope.args.kwonlyargs]
                        if any(arg.arg == mapping for arg in params):
                            candidate = _replace_expression(
                                lines[node.lineno - 1], node.value, f"{mapping}.get({key!r}, {node.value.value!r})",
                            )
            else:
                if isinstance(node, ast.Subscript):
                    arg = node.slice
                elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                      and node.func.attr in {"get", "pop", "setdefault"} and node.args):
                    arg = node.args[0]
                else:
                    continue
                if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                    continue
                key = arg.value
                if key in names:
                    rank = 2
                elif len(key) >= 6 and any(SequenceMatcher(None, key, n).ratio() >= .82 for n in names):
                    rank = 0
                    matches = [n for n in names if SequenceMatcher(None, key, n).ratio() >= .82]
                    receiver = node.value if isinstance(node, ast.Subscript) else node.func.value
                    if (len(matches) == 1 and isinstance(receiver, ast.Name)
                            and receiver.id in mappings.get(matches[0], ())
                            and arg.lineno == arg.end_lineno == node.lineno):
                        candidate = _replace_expression(lines[node.lineno - 1], arg, repr(matches[0]))
                else:
                    continue
            start = node.lineno
            found.setdefault((path, start), (rank, ContextSource(
                tool_name="read_file", file_path=path, line_number=start, content=lines[start - 1],
                relevance_note=(f"Check option wiring. Possible replacement: {candidate}"
                                if candidate else f"keyword argument or mapping key {key!r}"),
            )))
    return [source for _, source in sorted(found.values(), key=lambda item:
            (item[0], item[1].file_path, item[1].line_number))[:16]]


def focused_test_files(failed_ids: set[str], context: LocatedContext) -> list[str]:
    """Use only observed test files. Fall back to the suite for ambiguous IDs."""
    paths = {s.file_path for s in context.public_tests if s.file_path and is_test_path(s.file_path)}
    selected = set()
    for node in failed_ids:
        module, sep, name = node.partition("::")
        if not sep or not name:
            return []
        matches = [p for p in paths if p.endswith(".py") and (
            module == p or module == p[:-3].replace("/", ".")
            or module.startswith(p[:-3].replace("/", ".") + ".")
        )]
        if len(matches) != 1:
            return []
        selected.add(matches[0])
    return sorted(selected)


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
        # Bug reports often name both a public entry point and a lower-level
        # implementation. Keep the named method and its callers before incidental
        # frames from a failing formatter or test harness displace either.
        identifiers = set(re.findall(r"\b[A-Za-z_]\w*\b", query))
        referenced_types = {name for name in identifiers if re.fullmatch(r"[A-Z][a-z]+[A-Z]\w*", name)}
        quoted = set(re.findall(r"`([A-Za-z_]\w*)`", query))
        named = [c for c in chunks if not auxiliary(c) and (
            (c.chunk_type == "function" and (c.symbol_name in calls or c.symbol_name.split(".")[-1] in quoted))
            or (c.chunk_type == "class" and c.symbol_name in referenced_types)
        )]
        named.sort(key=lambda c: (c.symbol_name not in calls and c.symbol_name.split(".")[-1] not in quoted,
                                  -int("." in c.symbol_name), c.end_line - c.start_line, c.file_path))
        callers = [c for c in chunks if not auxiliary(c) and c.chunk_type == "function"
                   and any(re.search(r"\b" + re.escape(name) + r"\s*\(", c.content) for name in referenced_types)]
        callers.sort(key=lambda c: (-sum(t in c.content.lower() for t in title_terms), c.end_line - c.start_line))
        # Favor implementations that compare the literals/options in the report,
        # even when the failing entry point delegates to a differently named module.
        literal_terms = {t.casefold() for t in re.findall(r"\b[A-Z][A-Z_]{2,}\b|\b\w+_\w+\b", query)}
        literal_hits = []
        for c in chunks:
            if c.chunk_type != "function" or auxiliary(c):
                continue
            terms = {t.casefold() for t in re.findall(r"""['"]([A-Za-z_]\w*)['"]""", c.content)} & literal_terms
            if terms:
                literal_hits.append((c, terms))
        frequency = Counter(t for _, terms in literal_hits for t in terms)
        literal_hits.sort(key=lambda hit: (-sum(1 / frequency[t] for t in sorted(hit[1])),
                                           hit[0].end_line - hit[0].start_line, hit[0].file_path))
        selected = []
        for chunk in [*named, *callers[:2], *(c for c, _ in literal_hits[:2]), *exception_sites[:3], *(c for c in exact if not auxiliary(c)), *(h.chunk for h in hits)]:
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
            skill_prompt=render_skill_prompt_block(skill, compact=True), indexed_files=indexed_files,
            truncated_files=truncated_files, public_tests=test_sources,
            option_sources=option_references(query, indexed_files),
        )


def repeated_validation_writes(sources: list[ContextSource]) -> list[dict]:
    """Identify a write in a validation loop repeated by a subsequent commit loop.

    Only compare adjacent loops over the same expression in one guarded excerpt.
    The model must still relate these observations to the issue and propose edits.
    """
    findings = []
    for source in sources:
        path = source.file_path
        if not path or not source.line_number or is_test_path(path) or not path.endswith(".py"):
            continue
        if "raise " not in source.content or "except" not in source.content:
            continue
        try:
            tree = ast.parse(dedent(source.content))
        except (SyntaxError, ValueError, RecursionError):
            continue
        for block in ast.walk(tree):
            if not isinstance(block, ast.Try):
                continue
            for first, second in zip(block.body, block.body[1:]):
                if not (isinstance(first, ast.For) and isinstance(second, ast.For)
                        and len(first.body) > 1 and len(second.body) == 1
                        and not first.orelse and not second.orelse
                        and any(isinstance(n, ast.Raise) for n in ast.walk(first))):
                    continue
                write = first.body[-1]
                if not (isinstance(write, ast.Expr) and isinstance(write.value, ast.Call)
                        and isinstance(write.value.func, ast.Attribute)
                        and write.value.func.attr in {"update", "append", "extend", "add"}):
                    continue
                if (ast.dump(first.target) == ast.dump(second.target)
                        and ast.dump(first.iter) == ast.dump(second.iter)
                        and write.lineno == write.end_lineno
                        and ast.dump(write) == ast.dump(second.body[0])):
                    offset = source.line_number - 1
                    findings.append({
                        "remove_if_atomic": {"path": path, "start_line": offset + write.lineno, "after": []},
                        "keep_post_validation_write": f"{path}:L{offset + second.body[0].lineno}",
                    })
                    if len(findings) == 3:
                        return findings
    return findings
