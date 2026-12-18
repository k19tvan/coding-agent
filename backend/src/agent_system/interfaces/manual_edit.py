"""User-initiated saves of existing workspace text files, independent of agent tools."""
from __future__ import annotations

import codecs
from hashlib import sha256
import os
from pathlib import Path
import stat
from uuid import uuid4

from agent_system.core.security.approval import audited_action
from agent_system.subagents.bugfix_agent.patches import safe_path
from . import repo_upload
from .adapter import ConflictError, InvalidInputError

MAX_BYTES = 512 * 1024


def _target(root: Path, path: str) -> Path:
    repo_upload._check_path(path)
    # A path selected on an unrestricted host is not itself a write grant.
    # The server checks configured roots before invoking this module.
    if not (os.getenv("AGENT_ALLOWED_REPO_ROOT") or repo_upload.is_uploaded_repo(root)
            or (root / ".git").is_dir() or root == Path(os.getenv("DEFAULT_REPO_PATH") or "/").resolve()):
        raise ValueError("Select a Git repository or configure a workspace root")
    target = safe_path(root, path)
    info = target.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.access(target, os.W_OK)
            or info.st_size > MAX_BYTES or not info.st_mode & 0o222
            or root == root.parent or root == Path.home()
            or target.is_relative_to(Path(__file__).resolve().parents[2])
            or target.is_relative_to(Path(__file__).resolve().parents[3] / "tests/fixtures/sample_repo")):
        raise ValueError("Read-only file")
    for part in target.relative_to(root).parents:
        if getattr(root / part, "is_junction", lambda: False)():
            raise ValueError("Junction")
    return target


def _version(root: Path, path: str, data: bytes) -> str:
    # Bind the revision to the workspace and file, even for identical content.
    return sha256(os.fsencode(root) + b"\0" + path.encode() + b"\0" + data).hexdigest()


def _editable(path: str, data: bytes) -> bool:
    if len(data) > MAX_BYTES or repo_upload._excluded(path, data):
        return False
    # Never silently normalize a file that mixes CRLF, LF or legacy CR.
    rest = data.replace(b"\r\n", b"")
    return b"\r" not in rest and not (b"\r\n" in data and b"\n" in rest)


def edit_version(root: Path, path: str, data: bytes) -> str | None:
    try:
        _target(root, path)
        return _version(root, path, data) if _editable(path, data) else None
    except (ValueError, OSError, RuntimeError):
        return None


def _replace(root: Path, path: str, target: Path, before: bytes, after: bytes) -> None:
    """Pin the parent on POSIX and keep the original intact if staging fails."""
    original = target.stat()
    parent = target.parent.stat()
    directory = None
    temp = target.parent / f".manual-{uuid4().hex}"
    if os.open in os.supports_dir_fd:
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if directory is not None and not os.path.samestat(parent, os.fstat(directory)):
            raise ConflictError("Thư mục đã thay đổi. Hãy mở lại tệp.")
        staging = temp.name if directory is not None else temp
        dest = target.name if directory is not None else target
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                     0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(after)
                stream.flush()
                if hasattr(os, "fchmod"):
                    os.fchmod(stream.fileno(), original.st_mode & 0o777)
                os.fsync(stream.fileno())
            current = _target(root, path)
            if (not os.path.samestat(parent, current.parent.stat())
                    or not os.path.samestat(original, current.stat()) or current.read_bytes() != before):
                raise ConflictError("Tệp vừa thay đổi. Hãy tải lại trước khi lưu.")
            os.replace(staging, dest, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(staging, dir_fd=directory)
            except FileNotFoundError:
                pass
    finally:
        if directory is not None:
            os.close(directory)


def save_text(root: Path, session_id: str, body: dict) -> dict:
    if set(body) != {"path", "content", "version", "confirmed"} or body.get("confirmed") is not True:
        raise InvalidInputError("Cần xác nhận lưu đúng tệp đã mở.")
    path, content, version = body["path"], body["content"], body["version"]
    if not all(isinstance(s, str) for s in (path, content, version)) or not version:
        raise InvalidInputError("Thông tin lưu tệp không hợp lệ.")
    try:
        target = _target(root, path)
        before = target.read_bytes()
        if _version(root, path, before) != version:
            raise ConflictError("Tệp đã thay đổi từ lúc mở. Hãy sao chép bản nháp trước khi tải lại.")
        after = content.replace("\r\n", "\n").encode("utf-8")
        if before.startswith(codecs.BOM_UTF8):
            after = codecs.BOM_UTF8 + after
        if b"\r\n" in before:
            after = after.replace(b"\n", b"\r\n")
        if not _editable(path, before) or not _editable(path, after):
            raise InvalidInputError("Chỉ lưu tệp văn bản UTF-8 tối đa 512 KiB, không chứa khóa bí mật.")
        if len(after) > len(before) and repo_upload.is_uploaded_repo(root):
            # The hosted user must still be able to export the changed project.
            total = len(after) - len(before)
            for entry in root.rglob("*"):
                info = entry.lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    if total > repo_upload.MAX_TOTAL_BYTES:
                        raise InvalidInputError("Dự án vượt quá giới hạn tải xuống 32 MB.")
        if before != after:
            with audited_action("web_manual_edit", scope=str(root), requester="web-editor",
                                approver=f"session:{session_id}",
                                payload={"path": path, "before_sha256": sha256(before).hexdigest(),
                                         "after_sha256": sha256(after).hexdigest()}):
                _replace(root, path, target, before, after)
    except (ConflictError, InvalidInputError):
        raise
    except (ValueError, OSError, RuntimeError) as exc:
        raise InvalidInputError("Không thể ghi tệp này trong thư mục đang mở.") from exc
    return {"path": path, "edit_version": _version(root, path, after), "size": len(after)}
