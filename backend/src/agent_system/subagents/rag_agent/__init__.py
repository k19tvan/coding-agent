"""
RAG Codebase QA Agent package (UC-02).
"""

from agent_system.subagents.rag_agent.agent import QAAgent
from agent_system.subagents.rag_agent.chunking import ASTChunker, CodeChunk
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer, IndexStats
from agent_system.subagents.rag_agent.prompts import NOT_FOUND_MESSAGE, format_qa_prompt
from agent_system.subagents.rag_agent.retrieval import HybridRetriever, ScoredChunk

from .service import query_codebase

__all__ = [
    "query_codebase",
    "ASTChunker",
    "CodeChunk",
    "HybridRetriever",
    "IncrementalIndexer",
    "IndexStats",
    "NOT_FOUND_MESSAGE",
    "QAAgent",
    "ScoredChunk",
    "format_qa_prompt",
]
"""RAG Q&A subagent module (UC-02)."""
