"""Read-only T04 localization plus RAG over already guarded/redacted evidence.

Do not index the raw filesystem with IncrementalIndexer.index_repo here: all
content must first pass the repository tools' boundary and redaction checks.
"""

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
                if any(len(chunk.content) > 6000 for chunk in chunks):
                    lines = read.content.splitlines(keepends=True)
                    chunks = [CodeChunk(
                        chunk_id=f"bugfix:{path}:{start}", file_path=path,
                        symbol_name=Path(path).stem, start_line=start + 1,
                        end_line=min(start + 70, len(lines)), chunk_type="module",
                        content="".join(lines[start:start + 70]),
                    ) for start in range(0, len(lines), 60)]
                for chunk in chunks:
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
        retrieved = HybridRetriever(index).retrieve(query, top_k=8)
        trace.add("bugfix_retrieval", citations=[item.citation for item in retrieved])
        return LocatedContext(
            summary="Retrieved evidence:\n" + "\n".join(
                f"{item.citation}\n{item.chunk.content}" for item in retrieved
            ),
            sources=[ContextSource(
                tool_name="read_file", file_path=item.chunk.file_path,
                line_number=item.chunk.start_line, content=item.chunk.content,
                relevance_note=item.citation,
            ) for item in retrieved], files=gathered.files_found,
            skill_prompt=render_skill_prompt_block(skill),
        )
