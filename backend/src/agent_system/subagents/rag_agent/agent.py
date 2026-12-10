"""
QAAgent implementing the Subagent base contract for Grounded Codebase QA (UC-02).

Retrieves relevant code chunks using hybrid search, invokes the LLM with grounded context,
validates citations, and guarantees 'Not found in repository' fallback.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Sequence

from agent_system.core.contracts import (
    IssueRequest,
    IssueResult,
    IssueTicket,
)
from agent_system.core.llm.client import LLMClient, LLMMessage
from agent_system.core.llm.metered import complete_traced
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.base import Subagent
from agent_system.subagents.rag_agent.chunking import CodeChunk
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer
from agent_system.subagents.rag_agent.overview import is_project_overview
from agent_system.subagents.rag_agent.prompts import (
    NOT_FOUND_MESSAGE,
    format_qa_prompt,
)
from agent_system.subagents.rag_agent.retrieval import HybridRetriever, ScoredChunk

_CITATION_REGEX = re.compile(r"([A-Za-z0-9_\-./]+\.[a-zA-Z0-9]+):L(\d+)(?:-L?(\d+))?")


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

    def run(self, request: IssueRequest, trace: TraceRecorder) -> IssueResult:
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
        index_stats = self.indexer.index_repo(repo_p, on_file_indexed=lambda path, count: trace.add("rag_index_file", path=path, chunks=count))
        trace.add("rag_index_stats", **index_stats.to_dict())

        # 2. Formulate Query
        query_parts = [request.title]
        if request.description and request.description.strip() != request.title.strip():
            query_parts.append(request.description)
        if request.clarified_text:
            query_parts.append(f"Clarification: {request.clarified_text}")
        full_query = "\n".join(query_parts)

        # Explicit code-style identifiers must occur in the indexed corpus: a nearby
        # security/documentation chunk alone does not establish an OAuth/JWT implementation.
        query_identifiers = re.findall(r"\b[^\W\d]\w*\b", full_query, flags=re.UNICODE)
        explicit = {word for word in query_identifiers if "_" in word or (word.isupper() and len(word) >= 2) or re.search(r"[a-z][A-Z]|[A-Z]{2}[a-z]|[A-Za-z]\d", word)}
        missing = [word for word in explicit if word.casefold() not in self.indexer.vector_index.doc_freqs]
        overview = is_project_overview(full_query, repo_p)
        readme = sorted(
            (c for c in self.indexer.all_chunks() if c.file_path.casefold() == "readme.md"),
            key=lambda c: c.start_line,
        )[:self.top_k] if overview else []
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

        # 4. Check for Nonexistent Symbols / Out of Scope
        if not scored_chunks or scored_chunks[0].score < self.min_relevance_score:
            ticket = IssueTicket(
                type="question",
                priority="P3",
                priority_reason="Codebase inquiry",
                affected_files=[],
                acceptance_criteria=["Answer grounded with citations"],
                missing_info=[],
                route="answer",
                summary=request.title,
            )
            trace.add("rag_qa_finish", answer=NOT_FOUND_MESSAGE, cited_files=[])
            return IssueResult(
                status="completed",
                ticket=ticket,
                message=NOT_FOUND_MESSAGE,
                run_id=trace.run_id,
                trace=trace.steps,
            )

        # 5. Answer Generation
        chunks = [sc.chunk for sc in scored_chunks]
        answer_text = ""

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

        is_real_llm = self.llm is not None and getattr(self.llm, "name", "") not in ("fake", "offline")
        if is_real_llm:
            messages = format_qa_prompt(full_query, chunks)
            if readme:
                messages[0] = LLMMessage(role="system", content=messages[0].content +
                    " Summarize the project purpose in the question's language in two sentences. "
                    "Cite the supplied README source labels exactly.")
            started = time.perf_counter()
            trace.add("llm_request", provider=self.llm.name, model=getattr(self.llm, "model", ""))
            try:
                response = complete_traced(self.llm, trace, messages)
                trace.add("llm_response", usage=response.usage, duration_ms=round((time.perf_counter() - started) * 1000))
                answer_text = response.text.strip()
            except Exception as exc:
                trace.add("rag_llm_error", error_type=type(exc).__name__)
                answer_text = source_answer()
        else:
            answer_text = source_answer()

        # All citations must belong to retrieved evidence and fit actual source lines.
        citations = validate_answer_citations(answer_text, repo_p)
        matches = _CITATION_REGEX.findall(re.sub(r"```.*?```", "", answer_text, flags=re.S))
        allowed = [sc.chunk for sc in scored_chunks]
        valid = bool(citations) and len(citations) == len(set(matches)) and all(
            any(c["file_path"] == chunk.file_path and chunk.start_line <= c["start_line"] <= c["end_line"] <= chunk.end_line for chunk in allowed)
            for c in citations
        )
        if answer_text != NOT_FOUND_MESSAGE and not valid:
            trace.add("rag_citation_fallback", reason="Missing, invalid, or ungrounded citation")
            answer_text = source_answer()
            citations = validate_answer_citations(answer_text, repo_p)
        cited_files = list(dict.fromkeys(c["file_path"] for c in citations))

        # 7. Build IssueTicket and IssueResult
        ticket = IssueTicket(
            type="question",
            priority="P3",
            priority_reason="Codebase inquiry",
            affected_files=cited_files[:5],
            acceptance_criteria=["Answer grounded with citations"],
            missing_info=[],
            route="answer",
            summary=request.title,
        )

        trace.add(
            "rag_qa_finish",
            answer=answer_text[:200],
            cited_files=cited_files,
        )

        return IssueResult(
            status="completed",
            ticket=ticket,
            message=answer_text,
            run_id=trace.run_id,
            trace=trace.steps,
        )


def validate_answer_citations(text: str, repo_path: Path) -> list[dict[str, Any]]:
    """Validate ranges, reject escapes/sensitive sources, and return actual snippets."""
    from agent_system.core.security.policy import denied_path_reason
    root = repo_path.resolve()
    citations = []
    seen = set()
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    for path, start, end in _CITATION_REGEX.findall(text):
        start, end = int(start), int(end or start)
        key = (path, start, end)
        if key in seen or Path(path).is_absolute() or denied_path_reason(path):
            continue
        seen.add(key)
        target = root / path
        try:
            target.resolve().relative_to(root)
            if target.is_symlink() or target.stat().st_nlink > 1:
                continue
            lines = target.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        if 1 <= start <= end <= len(lines):
            citations.append({"file_path": path, "start_line": start, "end_line": end, "snippet": "\n".join(lines[start - 1:end])})
    return citations
