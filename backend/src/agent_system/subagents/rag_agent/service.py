"""Repository-scoped index reuse for HTTP codebase Q&A."""
from functools import lru_cache
from pathlib import Path
from threading import RLock
from uuid import uuid4

from agent_system.core.contracts import IssueRequest
from agent_system.core.trace import TraceRecorder
from .agent import QAAgent
from .indexer import IncrementalIndexer
from .prompts import NOT_FOUND_MESSAGE


@lru_cache(maxsize=8)
def _repository_index(root: Path):
    return IncrementalIndexer(root), RLock()


def query_codebase(query: str, repo_path: str, top_k: int = 5) -> dict:
    from agent_system.orchestrator.process import get_llm_client

    root = Path(repo_path).resolve()
    index, lock = _repository_index(root)
    request = IssueRequest(title=query.strip().splitlines()[0][:200], description=query, repo_path=str(root))
    trace = TraceRecorder(uuid4().hex)
    # QAAgent updates the mutable index before querying it. Serialize access per repo.
    with lock:
        result = QAAgent(llm=get_llm_client(), indexer=index, top_k=top_k).run(request, trace)
    trace.finish_run(result.status)
    trace.write()
    missing = result.message == NOT_FOUND_MESSAGE
    return {
        "answer": "Không tìm thấy trong repo." if missing else result.message,
        "insufficient_evidence": missing,
        "trace": trace.steps,
    }
