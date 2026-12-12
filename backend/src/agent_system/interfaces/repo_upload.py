"""Import a browser-selected source tree and export the edited copy.

Only the manifest supplies paths. Multipart filenames and client-side filters
are untrusted. A completed upload is published by a single directory rename.
"""
from __future__ import annotations

import io
import json
import os
import re
import stat
import tempfile
import threading
import unicodedata
import uuid
import zipfile
from pathlib import Path
from typing import BinaryIO

from python_multipart import FormParser
from python_multipart.multipart import Field, File, parse_options_header

from agent_system.core.security.policy import denied_path_reason
from agent_system.subagents.issue_agent.tools.list_files import _BINARY_EXTENSIONS, _is_ignored_dir

from .adapter import InvalidInputError

# Keep incoming trees within the repair agent's WorkspaceSnapshot limits.
MAX_FILES = 3_000
MAX_FILE_BYTES = 2_000_000
MAX_TOTAL_BYTES = 32_000_000
MAX_REQUEST_BYTES = MAX_TOTAL_BYTES + 3_000_000
MAX_COPIES = 64
_SLOT = threading.BoundedSemaphore(2)
_PUBLISH = threading.Lock()
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:LPT|COM)[1-9¹²³]) *(?:\.|$)", re.I)
_DOT_FILES = {".gitignore", ".gitattributes", ".editorconfig", ".dockerignore",
              ".prettierrc", ".eslintrc", ".flake8"}
_SKIP_DIRS = {"out", "env", "venv", "site-packages", "target", "coverage", "vendor", "cache", "caches",
              "__macosx", "bower_components"}
_SKIP_EXTENSIONS = (_BINARY_EXTENSIONS - {".lock", ".svg"}) | {
    ".log", ".jks", ".kdbx", ".keystore", ".pt", ".pth", ".ckpt", ".onnx", ".safetensors",
    ".h5", ".npz", ".npy", ".class", ".jar", ".wasm", ".o", ".a", ".iso", ".p8", ".der",
    ".ppk", ".woff", ".woff2", ".ttf",
}
_SECRET_NAME = re.compile(
    r"^(?:credentials?|secrets?|service[-_]?account|id_(?:rsa|ed25519|ecdsa|dsa)|"
    r"client[-_]secret|private[-_]key)(?:[._-]|$)", re.I
)
_SECRET = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|(?:\bsk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|uit_RSE_)[\w-]{12,}|"
    rb"AKIA[A-Z0-9]{16}|Bearer\s+[A-Za-z0-9._~-]{16,}|"
    rb"""(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)["']?\s*[:=]\s*["'][^"'\s]{8,}["']""",
    re.I,
)


def upload_root() -> Path | None:
    configured = os.getenv("AGENT_UPLOAD_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    # A restricted deployment must explicitly opt in to a separate upload root.
    if os.getenv("AGENT_ALLOWED_REPO_ROOT"):
        return None
    return (Path.home() / ".local/share/nhom20/uploads").resolve()


def is_uploaded_repo(path: Path) -> bool:
    """Accept an exact published tree, never its parent, staging area or a subdirectory."""
    root = upload_root()
    if root is None or path.parent.parent != root or not re.fullmatch("[0-9a-f]{32}", path.parent.name):
        return False
    marker = path.parent / ".name"
    return (path.is_dir() and not path.is_symlink() and not path.parent.is_symlink()
            and marker.is_file() and not marker.is_symlink() and marker.stat().st_size <= 255
            and marker.read_bytes() == path.name.encode("utf-8"))


def _check_path(value: str) -> None:
    if not isinstance(value, str) or len(value) > 768 or len(value.split("/")) > 32:
        raise InvalidInputError("Tên hoặc đường dẫn tệp không hợp lệ.")
    for part in value.split("/"):
        if (not part or part in (".", "..") or part != part.strip() or part.endswith(".")
                or re.search(r'[\\:<>"|?*\x00-\x1f\x7f]', part)
                or len(part.encode("utf-8")) > 255 or _DEVICE.match(part)):
            raise InvalidInputError("Đường dẫn phải nằm trong thư mục dự án.")


def _skip_dir(name: str) -> bool:
    name = name.casefold()
    return name.startswith(".") or name in _SKIP_DIRS or _is_ignored_dir(name)


def _excluded(path: str, data: bytes) -> bool:
    parts = path.casefold().split("/")
    name = parts[-1]
    if (any(_skip_dir(d) for d in parts[:-1]) or denied_path_reason(path) or _SECRET.search(path.encode())
            or (name.startswith(".") and name not in _DOT_FILES)
            or _SECRET_NAME.match(name) or Path(name).suffix in _SKIP_EXTENSIONS
            or b"\x00" in data or _SECRET.search(data)):
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _manifest(raw: bytes) -> tuple[str, list[str]]:
    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("name"), str):
        raise InvalidInputError("Thiếu tên thư mục dự án.")
    name, paths = doc["name"], doc.get("paths")
    _check_path(name)
    if "/" in name or name.startswith(".") or denied_path_reason(name) or _SECRET.search(name.encode()):
        raise InvalidInputError("Tên thư mục dự án không hợp lệ.")
    if not isinstance(paths, list) or not 1 <= len(paths) <= MAX_FILES:
        raise InvalidInputError("Chọn từ 1 đến 3.000 tệp mã nguồn.")
    seen: set[str] = set()
    for path in paths:
        _check_path(path)
        key = unicodedata.normalize("NFC", path).casefold()
        if key in seen:
            raise InvalidInputError("Danh sách có đường dẫn trùng nhau.")
        seen.add(key)
    if any(parent.as_posix() in seen for key in seen for parent in Path(key).parents):
        raise InvalidInputError("Một đường dẫn vừa là tệp vừa là thư mục.")
    return name, paths


def _receive(stream: BinaryIO, length: int, boundary: bytes, staging: Path) -> dict:
    paths: list[str] = []
    name = ""
    received = kept = total = 0
    complete = False

    def read_manifest(field: Field) -> None:
        nonlocal name, paths
        if paths or field.field_name != b"manifest" or not field.value or len(field.value) > 2_000_000:
            raise InvalidInputError("Danh sách tệp không hợp lệ.")
        name, paths = _manifest(field.value)
        (staging / name).mkdir()

    def receive_file(part: File) -> None:
        nonlocal received, kept, total
        try:
            if part.field_name != b"files" or received >= len(paths):
                raise InvalidInputError("Tệp gửi lên không khớp danh sách.")
            relative = paths[received]
            received += 1
            total += part.size
            if part.size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                raise InvalidInputError("Giới hạn 2 MB mỗi tệp và 32 MB mỗi lần tải.")
            part.file_object.seek(0)
            data = part.file_object.read()
            if _excluded(relative, data):
                return
            dest = staging / name / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(data)
            kept += 1
        finally:
            part.close()

    def finish() -> None:
        nonlocal complete
        complete = True

    parser = FormParser("multipart/form-data", read_manifest, receive_file, finish, boundary=boundary,
                        config={"MAX_BODY_SIZE": MAX_REQUEST_BYTES, "MAX_MEMORY_FILE_SIZE": MAX_FILE_BYTES,
                                "UPLOAD_ERROR_ON_BAD_CTE": True})
    while length:
        data = stream.read(min(64 * 1024, length))
        if not data:
            break
        parser.write(data)
        length -= len(data)
    parser.finalize()
    if length or not complete or received != len(paths):
        raise InvalidInputError("Tải lên chưa hoàn tất. Hãy chọn lại thư mục.")
    if not kept:
        raise InvalidInputError("Không còn tệp mã nguồn UTF-8 hợp lệ sau khi lọc.")
    (staging / ".name").write_bytes(name.encode("utf-8"))
    return {"name": name, "file_count": kept, "skipped": received - kept}


def import_repo(stream: BinaryIO, length: int, content_type: str) -> dict:
    root = upload_root()
    if not root:
        raise InvalidInputError("Máy chủ chưa cấu hình nơi lưu dự án.")
    if not 0 < length <= MAX_REQUEST_BYTES:
        raise InvalidInputError("Kích thước yêu cầu tải lên không hợp lệ.")
    if not _SLOT.acquire(blocking=False):
        raise InvalidInputError("Đang có nhiều lượt tải lên. Hãy thử lại sau.")
    try:
        media, options = parse_options_header(content_type)
        boundary = options.get(b"boundary", b"")
        if media != b"multipart/form-data" or not 1 <= len(boundary) <= 70:
            raise InvalidInputError("Yêu cầu phải là multipart/form-data.")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root, prefix=".incoming-") as tmp:
            staging = Path(tmp)
            result = _receive(stream, length, boundary, staging)
            published = root / uuid.uuid4().hex
            with _PUBLISH:
                if sum(not f.name.startswith(".") for f in root.iterdir()) >= MAX_COPIES:
                    raise InvalidInputError("Kho lưu trữ đã đầy. Hãy liên hệ người quản lý máy chủ.")
                staging.rename(published)
            return {**result, "repo_path": str(published / result["name"])}
    except InvalidInputError:
        raise
    except (ValueError, RecursionError, FileExistsError, NotADirectoryError) as exc:
        raise InvalidInputError("Dữ liệu tải lên không hợp lệ.") from exc
    finally:
        _SLOT.release()


def export_repo(raw_repo: str | None) -> tuple[str, bytes]:
    """Return only source files in a published copy, including approved edits."""
    if not raw_repo or not is_uploaded_repo(repo := Path(raw_repo)):
        raise InvalidInputError("Chỉ có thể tải xuống dự án đã tải lên.")
    buffer = io.BytesIO()
    total = count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for directory, dirs, files in os.walk(repo, followlinks=False):
            parent = Path(directory)
            dirs[:] = sorted(d for d in dirs if not _skip_dir(d) and not (parent / d).is_symlink())
            for filename in sorted(files):
                path = parent / filename
                relative = path.relative_to(repo).as_posix()
                _check_path(relative)
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE_BYTES:
                    continue
                if not path.resolve().is_relative_to(repo):
                    continue
                with path.open("rb") as source:
                    data = source.read(MAX_FILE_BYTES + 1)
                if len(data) > MAX_FILE_BYTES or _excluded(relative, data):
                    continue
                total += len(data)
                count += 1
                if count > MAX_FILES or total > MAX_TOTAL_BYTES:
                    raise InvalidInputError("Dự án vượt quá giới hạn tải xuống.")
                archive.writestr(relative, data)
    if not count:
        raise InvalidInputError("Không có tệp mã nguồn hợp lệ để tải xuống.")
    return repo.name, buffer.getvalue()
