"""
QAAgent implementing the Subagent base contract for Grounded Codebase QA (UC-02).

Retrieves relevant code chunks using hybrid search, invokes the LLM with grounded context,
validates citations, and guarantees 'Not found in repository' fallback.
"""

from __future__ import annotations

import re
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
        matches = _CITATION_REGEX.findall(text)
        valid_files: list[str] = []

        for file_rel, start_str, end_str in matches:
            file_p = (repo_path / file_rel).resolve()
            if not file_p.is_file():
                continue

            try:
                line_count = len(file_p.read_text(encoding="utf-8", errors="replace").splitlines())
                start_l = int(start_str)
                end_l = int(end_str) if end_str else start_l
                if 1 <= start_l <= line_count and start_l <= end_l:
                    valid_files.append(file_rel)
            except OSError:
                continue

        return list(dict.fromkeys(valid_files))

    def _generate_offline_answer(self, query: str, scored_chunks: list[ScoredChunk]) -> str:
        """
        Deterministic answer generation for tests/offline mode when no real LLM is used.
        """
        if not scored_chunks or scored_chunks[0].score < self.min_relevance_score:
            return NOT_FOUND_MESSAGE

        top = scored_chunks[0].chunk
        lines = [line.strip() for line in top.content.splitlines() if line.strip()]
        snippet_summary = lines[0] if lines else top.symbol_name

        return (
            f"The symbol `{top.symbol_name}` is defined in `{top.citation}`:\n"
            f"```python\n{top.content}\n```\n"
            f"Reference: `{top.citation}`."
        )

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
        index_stats = self.indexer.index_repo(repo_p)
        trace.add("rag_index_stats", **index_stats.to_dict())

        # 2. Formulate Query
        query_parts = [request.title]
        if request.description and request.description.strip() != request.title.strip():
            query_parts.append(request.description)
        if request.clarified_text:
            query_parts.append(f"Clarification: {request.clarified_text}")
        full_query = "\n".join(query_parts)

        # 3. Hybrid Retrieval
        scored_chunks = self.retriever.retrieve(full_query, top_k=self.top_k)
        trace.add(
            "rag_retrieval",
            query=full_query,
            retrieved_count=len(scored_chunks),
            top_citations=[sc.citation for sc in scored_chunks],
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

        is_real_llm = self.llm is not None and getattr(self.llm, "name", "") not in ("fake", "offline")
        if is_real_llm:
            messages = format_qa_prompt(full_query, chunks)
            try:
                response = complete_traced(self.llm, trace, messages)
                answer_text = response.text.strip()
            except Exception as exc:
                trace.add("rag_llm_error", error=str(exc))
                answer_text = self._generate_offline_answer(full_query, scored_chunks)
        else:
            answer_text = self._generate_offline_answer(full_query, scored_chunks)

        # 6. Validate Citations
        cited_files = self._validate_citations(answer_text, repo_p)

        # If LLM failed to include citation but found chunk, ensure citation is included
        if not cited_files and answer_text != NOT_FOUND_MESSAGE and scored_chunks:
            top_chunk = scored_chunks[0].chunk
            answer_text += f"\n\nSource citation: `{top_chunk.citation}`."
            cited_files = [top_chunk.file_path]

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
