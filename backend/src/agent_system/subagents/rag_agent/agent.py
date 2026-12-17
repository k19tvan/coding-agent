"""
QAAgent implementing the Subagent base contract for Grounded Codebase QA (UC-02).

Retrieves relevant code chunks using hybrid search, invokes the LLM with grounded context,
validates citations, and guarantees 'Not found in repository' fallback.
"""

from __future__ import annotations

import hashlib
import time
import re
from pathlib import Path
from typing import Any, Sequence

from agent_system.core.contracts import (
    IssueRequest,
    IssueResult,
    IssueTicket,
)
from agent_system.core.llm.client import LLMClient
from agent_system.core.trace import TraceRecorder
from agent_system.core.security.audit_logger import redact_payload
from agent_system.subagents.base import Subagent
from agent_system.subagents.rag_agent.chunking import CodeChunk
from agent_system.subagents.rag_agent.citations import extract_source_ranges
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer, read_indexable_text
from agent_system.subagents.rag_agent.overview import is_project_overview, root_readme
from agent_system.subagents.rag_agent.prompts import NOT_FOUND_MESSAGE
from agent_system.subagents.rag_agent.repository_qa import RepositoryReader
from agent_system.subagents.rag_agent.retrieval import HybridRetriever, ScoredChunk

def uses_live_model(llm: LLMClient | None) -> bool:
    return llm is not None and getattr(llm, "name", "") not in ("fake", "offline")


class QAAgent:
    """
    Codebase Question-Answering subagent.
    Implements Subagent.run(request, trace) -> IssueResult.
    """

    def __init__(
        self,
        llm: LLMClient | None = None,
        indexer: IncrementalIndexer | None = None,
        retriever: HybridRetriever | None = None,
        top_k: int = 5,
        min_relevance_score: float = 0.15,
    ) -> None:
        self.llm = llm
        self.indexer = indexer or IncrementalIndexer()
        self.retriever = retriever or HybridRetriever(self.indexer)
        self.top_k = top_k
        self.min_relevance_score = min_relevance_score

    def _validate_citations(self, text: str, repo_path: Path) -> list[str]:
        """
        Validate cited sources in the answer. Returns list of valid relative file paths.
        """
        return list(dict.fromkeys(c["file_path"] for c in validate_answer_citations(text, repo_path)))

    def _generate_offline_answer(self, query: str, scored_chunks: list[ScoredChunk]) -> str:
        """
        Deterministic answer generation for tests/offline mode when no real LLM is used.
        """
        if not scored_chunks or scored_chunks[0].score < self.min_relevance_score:
            return NOT_FOUND_MESSAGE

        evidence = [sc.chunk for sc in scored_chunks if sc.score >= self.min_relevance_score]
        # Extractive mode shows the primary source and links the remaining evidence concisely.
        top = evidence[0]
        excerpt = "\n".join(top.content.splitlines()[:60])
        references = "\n".join(f"- `{c.symbol_name}`: `{c.citation}`" for c in evidence[:5])
        return f"Source excerpt — `{top.citation}`:\n```{('python' if top.file_path.endswith('.py') else 'text')}\n{excerpt}\n```\n\nReferences:\n{references}"

    def run(
        self, request: IssueRequest, trace: TraceRecorder, *, history: Sequence[dict[str, str]] = (),
    ) -> IssueResult:
        """
        Execute codebase question answering with grounded citations.
        """
        repo_p = Path(request.repo_path).resolve()
        trace.add("rag_qa_start", title=request.title, repo_path=str(repo_p))

        if not repo_p.is_dir():
            trace.add("rag_qa_error", error=f"Repository not found: {repo_p}")
            return IssueResult(
                status="failed",
                message=f"Target repository path does not exist or is not a directory: '{request.repo_path}'",
                run_id=trace.run_id,
                trace=trace.steps,
            )

        # 1. Incremental Indexing
        trace.add("rag_index_start")
        started = time.perf_counter()
        index_stats = self.indexer.index_repo(repo_p, on_file_indexed=lambda path, count: trace.add("rag_index_file", path=path, chunks=count))
        trace.add("rag_index_stats", duration_ms=round((time.perf_counter()-started)*1000), **index_stats.to_dict())

        # 2. Formulate Query
        # The web and chat adapters derive the title from the first 200/80
        # characters. Do not duplicate that prefix on multiline or long queries.
        title = request.title.strip()
        description = (request.description or "").strip()
        query_parts = [title]
        if description:
            query_parts = [description] if description.startswith(title) else [title, description]
        if request.clarified_text:
            query_parts.append(f"Clarification: {request.clarified_text}")
        full_query = "\n".join(query_parts)

        if uses_live_model(self.llm):
            assert self.llm is not None
            reader = RepositoryReader(self.llm, trace, full_query, history, self.top_k)
            try:
                message = reader.answer(self.indexer, repo_p)
            except Exception as exc:
                # Never turn an interrupted analysis into a claim that a feature is absent.
                trace.add("rag_llm_error", error_type=type(exc).__name__, batches=reader.batches)
                message = "Chưa hoàn tất phân tích mã nguồn. Hãy thử lại sau."
                # For an invalid citation, show only a verified excerpt if available.
                if any(step["step"] == "rag_citation_fallback" for step in trace.steps):
                    fallback = self.retriever.retrieve(full_query, top_k=self.top_k)
                    excerpt = self._generate_offline_answer(full_query, fallback)
                    if excerpt != NOT_FOUND_MESSAGE:
                        message += "\n\n" + excerpt
                return self._result(message, request, trace, repo_p, status="failed")
            if index_stats.truncated:
                message += "\n\nMột số tệp vượt giới hạn đọc. Kết luận chỉ áp dụng cho phần đã phân tích."
            return self._result(message, request, trace, repo_p)

        # Deterministic retrieval is reserved for local offline evaluations.
        # Explicit code-style identifiers must occur in the indexed corpus: a nearby
        # security/documentation chunk alone does not establish an OAuth/JWT implementation.
        query_identifiers = re.findall(r"\b[^\W\d]\w*\b", full_query, flags=re.UNICODE)
        explicit = {word for word in query_identifiers if "_" in word or (word.isupper() and len(word) >= 2) or re.search(r"[a-z][A-Z]|[A-Z]{2}[a-z]|[A-Za-z]\d", word)}
        missing = [word for word in explicit if word.casefold() not in self.indexer.vector_index.doc_freqs]
        overview = is_project_overview(full_query, repo_p)
        readme = []
        if overview:
            indexed = self.indexer.all_chunks()
            path = root_readme({chunk.file_path for chunk in indexed if chunk.content.strip()})
            readme = sorted(
                (chunk for chunk in indexed if chunk.file_path == path and chunk.content.strip()),
                key=lambda chunk: chunk.start_line,
            )[:self.top_k]
        if readme:
            scored_chunks = [ScoredChunk(c, 1.0, 0.0, 0.0) for c in readme]
        elif missing:
            trace.add("rag_missing_identifiers", count=len(missing))
            scored_chunks = []
        else:
            scored_chunks = self.retriever.retrieve(full_query, top_k=self.top_k)
        trace.add(
            "rag_retrieval",
            query=full_query,
            retrieved_count=len(scored_chunks),
            top_citations=[sc.citation for sc in scored_chunks],
            fusion="root_readme" if readme else "rrf",
            embedder=getattr(getattr(self.indexer.dense_store, "embedder", None), "name", None),
        )

        if not scored_chunks or scored_chunks[0].score < self.min_relevance_score:
            return self._result(NOT_FOUND_MESSAGE, request, trace, repo_p)

        def source_answer() -> str:
            if readme:
                for chunk in readme:
                    lines = []
                    for line in chunk.content.splitlines():
                        line = line.strip()
                        if line.startswith(("```", "~~~", "|")):
                            break
                        if line and line[0] not in "#![<-":
                            lines.append(line.removeprefix(">").strip())
                        if len(lines) == 3:
                            break
                    if lines:
                        return " ".join(lines) + f" (`{chunk.citation}`)"
            return self._generate_offline_answer(full_query, scored_chunks)

        return self._result(source_answer(), request, trace, repo_p)

    def _result(
        self, answer_text: str, request: IssueRequest, trace: TraceRecorder,
        repo_p: Path, *, status: str = "completed",
    ) -> IssueResult:
        answer_text = redact_payload(answer_text)
        hashes = {name: meta.sha256 for name, meta in self.indexer.files.items()} if uses_live_model(self.llm) else None
        citations = validate_answer_citations(answer_text, repo_p, hashes=hashes)
        cited_files = list(dict.fromkeys(c["file_path"] for c in citations))
        if hashes is not None and len(set(extract_source_ranges(answer_text))) != len(citations):
            trace.add("rag_citation_fallback", reason="Source unavailable or changed")
            answer_text = "Nguồn đã thay đổi hoặc không còn đọc được. Hãy gửi lại câu hỏi."
            cited_files = []
            status = "failed"

        ticket = IssueTicket(
            type="question",
            priority="P3",
            priority_reason="Codebase inquiry",
            affected_files=cited_files[:5],
            acceptance_criteria=["Answer grounded with citations"],
            missing_info=[],
            route="answer",
            summary=redact_payload(request.title),
        )

        trace.add(
            "rag_qa_finish",
            answer=answer_text[:200],
            cited_files=cited_files,
        )

        return IssueResult(
            status=status,
            ticket=ticket,
            message=answer_text,
            run_id=trace.run_id,
            trace=trace.steps,
        )


def validate_answer_citations(
    text: str, repo_path: Path, *, hashes: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Validate ranges, reject escapes/sensitive sources, and return actual snippets."""
    from agent_system.core.security.policy import denied_path_reason
    root = repo_path.resolve()
    citations = []
    seen = set()
    files: dict[str, list[str]] = {}
    for path, start, end in extract_source_ranges(text):
        key = (path, start, end)
        if key in seen or Path(path).is_absolute() or denied_path_reason(path):
            continue
        seen.add(key)
        if ".." in Path(path).parts:
            continue
        if path not in files:
            source = read_indexable_text(root, root / path)
            if source is None or (hashes is not None and hashlib.sha256(source.encode()).hexdigest() != hashes.get(path)):
                continue
            files[path] = source.splitlines()
        lines = files[path]
        if 1 <= start <= end <= len(lines):
            citations.append({"file_path": path, "start_line": start, "end_line": end, "snippet": redact_payload("\n".join(lines[start - 1:end]))})
    return citations
