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

from .contracts import BugFixRequest, LocatedContext
from .patches import is_test_path


class RepositoryContext:
    def __init__(self, *, registry=None, skills_root: Path | None = None):
        self.registry = registry if registry is not None else default_registry
        self.loader = SkillLoader(skills_root)

    def locate(self, request: BugFixRequest, trace: TraceRecorder) -> LocatedContext:
        bound = self.registry.for_workspace(request.issue.repo_path, run_id=trace.run_id)
        skill = self.loader.load("bug-fix", registry=bound, agent_role="read_only")
        scoped = SkillScopedRegistry.from_skill(
            TracingRegistry(bound, trace), skill, agent_role="read_only",
        )
        trace.add("skill_start", skill=skill.name, version=skill.version, run_id=trace.run_id)
        index = IncrementalIndexer()
        try:
            gathered = bug_fix_context(
                GatherContextInput(**request.issue.model_dump(exclude={"request_id"})), scoped,
            )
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
                *[p for p in gathered.files_found if p.endswith(".py") and not is_test_path(p)],
                *[p for p in observed if is_test_path(p)],
            ]))[:32]
            remaining_chars = 300_000
            for path in paths:
                if remaining_chars <= 0:
                    break
                read = scoped.call("read_file", ReadFileInput(
                    repo_path=request.issue.repo_path, file_path=path,
                    max_chars=min(40000, remaining_chars),
                ))
                if not read.success or not read.content or read.end_line < 1:
                    continue
                remaining_chars -= len(read.content)
                chunks = (
                    ASTChunker().chunk_python(read.content, path) if path.endswith(".py")
                    else [CodeChunk(
                        chunk_id=f"bugfix:{path}", file_path=path, symbol_name=Path(path).stem,
                        start_line=read.start_line, end_line=read.end_line,
                        chunk_type="module", content=read.content,
                    )]
                )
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
                    gathered.sources.append(ContextSource(
                        tool_name="read_file", file_path=path, line_number=chunk.start_line,
                        content=chunk.content, relevance_note=chunk.citation,
                    ))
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
        exact = [chunk for chunk in index.all_chunks() if chunk.chunk_type == "function"
                 and chunk.symbol_name in calls]
        exact.sort(key=lambda chunk: ("." not in chunk.symbol_name, chunk.file_path, chunk.start_line))
        ranked = [*exact, *(item.chunk for item in HybridRetriever(index).retrieve(query, top_k=8))]
        selected = list({c.chunk_id: c for c in ranked}.values())[:6]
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
            skill_prompt=render_skill_prompt_block(skill),
        )
