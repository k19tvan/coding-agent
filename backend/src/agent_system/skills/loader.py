"""Secure, fail-closed loader for SKILL.md specifications.

Security invariants enforced on every skill load:
1. Skill name must match `SKILL_NAME_RE` and cannot contain path separators, drive letters,
   null bytes, or `..` traversal segments.
2. The skills root, skill directory, and every nested entry must reside within the trusted
   skills root and cannot be symlinks, junctions, or Windows reparse points.
3. Skill directories are specification-only: scripts, executables, shared libraries, bytecode,
   files with shebangs (`#!`), POSIX executable bits, or binary magic headers/null bytes are
   rejected with `SkillSecurityError`.
4. `SKILL.md` front matter is parsed exclusively with `UniqueKeySafeLoader` (a subclass of
   `yaml.SafeLoader` that rejects YAML merge keys (`<<` / `tag:yaml.org,2002:merge`) before
   flattening, rejects duplicate keys and cyclic aliases at all mapping depths, and enforces
   `MAX_YAML_DEPTH` and `MAX_YAML_NODES` bounds; ordinary non-cyclic shared anchors are
   permitted within those bounds, and quoted `"<<"` / `'<<'` scalars are treated as ordinary
   strings).
5. Contract metadata must satisfy `SkillContract` (`extra="forbid"`), `contract.name` must
   match the directory name, and `allowed_tools` is checked against the active registry,
   agent allowlist, and role policy.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections.abc import Collection, Hashable
from pathlib import Path, PureWindowsPath
from typing import Any

import yaml

from agent_system.core.redaction import redact_secrets
from agent_system.skills.contracts import (
    LoadedSkill,
    SKILL_NAME_RE,
    SkillContract,
    SkillContractError,
    SkillNotFoundError,
    SkillSecurityError,
    _check_acyclic_and_bounds,
    validate_skill_contract,
)
from agent_system.skills.permissions import SkillScopedRegistry, validate_skill_permissions
from agent_system.skills.prompt_boundary import neutralize_skill_delimiters

DEFAULT_SKILLS_ROOT = Path(__file__).resolve().parents[4] / "skills"
MAX_YAML_DEPTH = 32
MAX_YAML_NODES = 1_000
YAML_MERGE_TAG = "tag:yaml.org,2002:merge"

FORBIDDEN_EXTENSIONS: frozenset[str] = frozenset({
    ".sh",
    ".bash",
    ".zsh",
    ".ksh",
    ".csh",
    ".py",
    ".pyw",
    ".pyc",
    ".pyo",
    ".pyd",
    ".pyz",
    ".whl",
    ".egg",
    ".ps1",
    ".psm1",
    ".psd1",
    ".bat",
    ".cmd",
    ".vbs",
    ".vbe",
    ".js",
    ".jse",
    ".mjs",
    ".cjs",
    ".ts",
    ".wsf",
    ".wsh",
    ".hta",
    ".sct",
    ".rb",
    ".pl",
    ".php",
    ".lua",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".com",
    ".msi",
    ".scr",
    ".pif",
    ".cpl",
    ".msc",
    ".lnk",
    ".reg",
    ".inf",
    ".jar",
    ".class",
    ".wasm",
})

_MAX_SKILL_FILE_BYTES = 1_048_576
_SCAN_CHUNK_BYTES = 65_536

_BINARY_MAGIC_PREFIXES: tuple[bytes, ...] = (
    b"MZ",
    b"\x7fELF",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\x00asm",
)


class UniqueKeySafeLoader(yaml.SafeLoader):
    """YAML SafeLoader enforcing strict, fail-closed skill front-matter policy.

    YAML policy:
    - YAML merge keys (`<<` / `tag:yaml.org,2002:merge` / explicit `!!merge`) are rejected
      before flattening; `yaml.SafeLoader.flatten_mapping` is never invoked so merge
      expansion cannot occur.
    - Quoted `"<<"` / `'<<'` keys and `<<` inside scalar strings carry `tag:yaml.org,2002:str`
      and are treated as ordinary string scalars rather than merge keys.
    - Ordinary non-cyclic shared YAML anchors/aliases (without `<<`) are allowed within
      `MAX_YAML_DEPTH` and `MAX_YAML_NODES` bounds.
    - Duplicate keys, direct/indirect cyclic aliases, excessive nesting depth or node counts,
      and unsafe YAML tags are rejected.
    """

    def __init__(self, stream: Any) -> None:
        super().__init__(stream)
        self._active_node_ids: set[int] = set()
        self._constructed_node_count: int = 0

    def flatten_mapping(self, node: yaml.MappingNode) -> None:
        for key_node, _ in node.value:
            if getattr(key_node, "tag", None) == YAML_MERGE_TAG:
                raise SkillContractError(
                    "YAML merge key ('<<') is prohibited in skill front matter"
                )

    def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
        if getattr(node, "tag", None) == YAML_MERGE_TAG:
            raise SkillContractError(
                "YAML merge key ('<<') is prohibited in skill front matter"
            )
        node_id = id(node)
        if node_id in self._active_node_ids or node in self.recursive_objects:
            raise SkillContractError(
                "Cyclic YAML alias or self-referential structure detected in skill front matter"
            )
        if len(self._active_node_ids) >= MAX_YAML_DEPTH:
            raise SkillContractError(
                f"Skill YAML front matter exceeds maximum nesting depth ({MAX_YAML_DEPTH})"
            )
        self._constructed_node_count += 1
        if self._constructed_node_count > MAX_YAML_NODES:
            raise SkillContractError(
                f"Skill YAML front matter exceeds maximum node count ({MAX_YAML_NODES})"
            )
        self._active_node_ids.add(node_id)
        try:
            return super().construct_object(node, deep=True)
        except yaml.constructor.ConstructorError as exc:
            if "recursive" in str(exc).lower() or "unconstructable" in str(exc).lower():
                raise SkillContractError(
                    "Cyclic YAML alias or self-referential structure detected in skill front matter"
                ) from exc
            raise
        finally:
            self._active_node_ids.discard(node_id)

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        if not isinstance(node, yaml.MappingNode):
            raise SkillContractError("Expected a mapping node in skill YAML front matter")
        self.flatten_mapping(node)
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, Hashable):
                safe_key = neutralize_skill_delimiters(redact_secrets(str(key)))[:120]
                raise SkillContractError(f"Unhashable YAML key '{safe_key}' in skill front matter")
            if key in mapping:
                safe_key = neutralize_skill_delimiters(redact_secrets(str(key)))[:120]
                raise SkillContractError(f"Duplicate YAML key '{safe_key}' in skill front matter")
            mapping[key] = self.construct_object(value_node, deep=True)
        return mapping


def compute_skill_content_hash(content: str) -> str:
    """Compute a deterministic `sha256:<12-hex>` content hash over LF-normalized UTF-8 SKILL.md text."""
    normalized_lf = content.replace("\r\n", "\n").replace("\r", "\n")
    digest = hashlib.sha256(normalized_lf.encode("utf-8")).hexdigest()[:12]
    return f"sha256:{digest}"


def parse_skill_markdown(content: str) -> tuple[dict[str, Any], str]:
    """Extract and parse YAML front matter and Markdown body from `SKILL.md` content."""
    if not isinstance(content, str):
        raise SkillContractError("SKILL.md content must be a string")

    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.startswith("\ufeff"):
        normalized = normalized[1:]

    if not normalized.startswith("---\n"):
        raise SkillContractError(
            "SKILL.md must begin with YAML front matter delimited by '---' on the first line"
        )

    rest = normalized[4:]
    closing_match = re.search(r"(?m)^---[ \t]*(?:\n|$)", rest)
    if closing_match is None:
        raise SkillContractError(
            "SKILL.md is missing a closing '---' YAML front matter delimiter"
        )

    yaml_text = rest[: closing_match.start()]
    markdown_body = rest[closing_match.end() :].strip()

    if not yaml_text.strip():
        raise SkillContractError("SKILL.md YAML front matter cannot be empty")

    try:
        parsed = yaml.load(yaml_text, Loader=UniqueKeySafeLoader)
    except SkillContractError:
        raise
    except RecursionError as exc:
        raise SkillContractError(
            "Cyclic or excessively deep YAML structure in SKILL.md"
        ) from exc
    except yaml.YAMLError as exc:
        safe_err = neutralize_skill_delimiters(redact_secrets(str(exc)))[:300]
        raise SkillContractError(f"Malformed YAML front matter in SKILL.md: {safe_err}") from exc

    if not isinstance(parsed, dict) or not parsed:
        raise SkillContractError("SKILL.md YAML front matter must parse to a non-empty mapping")

    _check_acyclic_and_bounds(parsed, "front_matter")
    return parsed, markdown_body


def _is_reparse_or_link(path: Path) -> bool:
    """Return True if `path` is a symlink, Windows junction, or filesystem reparse point."""
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True

    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True

    try:
        st = os.lstat(path)
    except OSError:
        return False

    if stat.S_ISLNK(st.st_mode):
        return True

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    file_attrs = getattr(st, "st_file_attributes", 0)
    if reparse_flag and (file_attrs & reparse_flag):
        return True

    return False


def _validate_requested_skill_name(skill_name: str) -> str:
    if not isinstance(skill_name, str) or not skill_name.strip():
        raise SkillContractError("Skill name must be a non-empty string")

    if (
        "\x00" in skill_name
        or ".." in skill_name
        or "/" in skill_name
        or "\\" in skill_name
        or ":" in skill_name
        or skill_name.startswith((".", "~"))
        or Path(skill_name).is_absolute()
        or PureWindowsPath(skill_name).drive
    ):
        raise SkillSecurityError(
            f"Invalid skill name '{skill_name}': path traversal, separators, and drive letters are prohibited"
        )

    if not SKILL_NAME_RE.fullmatch(skill_name):
        raise SkillContractError(
            f"Invalid skill name '{skill_name}': must match {SKILL_NAME_RE.pattern}"
        )

    return skill_name


def _inspect_file_safety(file_path: Path, rel_path: str, skill_name: str) -> None:
    suffixes = {s.lower() for s in file_path.suffixes}
    if file_path.suffix:
        suffixes.add(file_path.suffix.lower())

    forbidden_found = suffixes & FORBIDDEN_EXTENSIONS
    if forbidden_found:
        raise SkillSecurityError(
            f"Skill '{skill_name}' contains prohibited script or executable file: {rel_path}"
        )

    if os.name != "nt":
        try:
            mode = file_path.stat().st_mode
        except OSError as exc:
            raise SkillSecurityError(
                f"Skill '{skill_name}' contains unreadable file '{rel_path}': {exc}"
            ) from exc
        if mode & 0o111:
            raise SkillSecurityError(
                f"Skill '{skill_name}' contains file with executable permission bits: {rel_path}"
            )

    has_null_byte = False
    total_bytes = 0
    try:
        with file_path.open("rb") as handle:
            head = handle.read(4096)
            total_bytes += len(head)
            if b"\x00" in head:
                has_null_byte = True
            while not has_null_byte:
                chunk = handle.read(_SCAN_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > _MAX_SKILL_FILE_BYTES:
                    raise SkillSecurityError(
                        f"Skill '{skill_name}' file '{rel_path}' exceeds maximum safe specification size"
                    )
                if b"\x00" in chunk:
                    has_null_byte = True
    except SkillSecurityError:
        raise
    except OSError as exc:
        raise SkillSecurityError(
            f"Skill '{skill_name}' file '{rel_path}' could not be inspected safely: {exc}"
        ) from exc

    head_no_bom = head[3:] if head.startswith(b"\xef\xbb\xbf") else head
    if head_no_bom.startswith(b"#!"):
        raise SkillSecurityError(
            f"Skill '{skill_name}' contains a file with an executable shebang: {rel_path}"
        )

    if head.startswith(_BINARY_MAGIC_PREFIXES) or has_null_byte:
        raise SkillSecurityError(
            f"Skill '{skill_name}' contains a prohibited binary or executable file: {rel_path}"
        )


def _scan_skill_directory(candidate: Path, resolved_dir: Path, skill_name: str) -> None:
    for dirpath, dirnames, filenames in os.walk(candidate, topdown=True, followlinks=False):
        current_dir = Path(dirpath)

        for dname in list(dirnames):
            sub_dir = current_dir / dname
            rel_dir = sub_dir.relative_to(candidate).as_posix()
            if _is_reparse_or_link(sub_dir):
                raise SkillSecurityError(
                    f"Skill '{skill_name}' contains a symlink or junction directory: {rel_dir}"
                )
            try:
                sub_resolved = sub_dir.resolve()
                sub_resolved.relative_to(resolved_dir)
            except (OSError, ValueError) as exc:
                raise SkillSecurityError(
                    f"Skill '{skill_name}' subdirectory '{rel_dir}' escapes the skill root"
                ) from exc

        for fname in filenames:
            file_path = current_dir / fname
            rel_file = file_path.relative_to(candidate).as_posix()
            if _is_reparse_or_link(file_path):
                raise SkillSecurityError(
                    f"Skill '{skill_name}' contains a symlink or reparse file: {rel_file}"
                )
            try:
                file_resolved = file_path.resolve()
                file_resolved.relative_to(resolved_dir)
            except (OSError, ValueError) as exc:
                raise SkillSecurityError(
                    f"Skill '{skill_name}' file '{rel_file}' escapes the skill root"
                ) from exc

            _inspect_file_safety(file_path, rel_file, skill_name)


def _resolve_pinned_version(contract: SkillContract, content_hash: str) -> str:
    if contract.version is None:
        return content_hash
    if contract.version.lower().startswith("sha256:"):
        if contract.version != content_hash:
            raise SkillContractError(
                f"Skill '{contract.name}' front-matter version '{contract.version}' "
                f"does not match actual SKILL.md content hash '{content_hash}'"
            )
        return content_hash
    if "+sha256:" in contract.version.lower():
        if not contract.version.endswith(f"+{content_hash}"):
            raise SkillContractError(
                f"Skill '{contract.name}' front-matter version '{contract.version}' "
                f"does not match actual SKILL.md content hash '{content_hash}'"
            )
        return contract.version
    return f"{contract.version}+{content_hash}"


class SkillLoader:
    """Loads and validates `SKILL.md` specifications from a trusted skills root directory."""

    def __init__(
        self,
        skills_root: str | Path | None = None,
        *,
        registry: Any | None = None,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> None:
        self.skills_root = Path(skills_root) if skills_root is not None else DEFAULT_SKILLS_ROOT
        self.registry = registry
        self.agent_allowed_tools = (
            frozenset(agent_allowed_tools) if agent_allowed_tools is not None else None
        )
        self.agent_role = agent_role

    def _resolve_root(self) -> Path:
        raw_root = Path(self.skills_root).expanduser()
        if raw_root.exists() and _is_reparse_or_link(raw_root):
            raise SkillSecurityError(
                f"Skills root '{raw_root}' cannot be a symlink or junction"
            )
        resolved_root = raw_root.resolve()
        if not resolved_root.exists() or not resolved_root.is_dir():
            raise SkillNotFoundError(f"Skills root directory does not exist: {resolved_root}")
        return resolved_root

    def load(
        self,
        skill_name: str,
        *,
        registry: Any | None = None,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> LoadedSkill:
        """Load, security-scan, and validate a single skill by directory name."""
        validated_name = _validate_requested_skill_name(skill_name)
        root = self._resolve_root()
        candidate = root / validated_name

        if _is_reparse_or_link(candidate):
            raise SkillSecurityError(
                f"Skill directory '{validated_name}' cannot be a symlink or junction"
            )

        if not candidate.exists() or not candidate.is_dir():
            raise SkillNotFoundError(f"Skill '{validated_name}' does not exist in {root}")

        try:
            resolved_dir = candidate.resolve()
            resolved_dir.relative_to(root)
        except (OSError, ValueError) as exc:
            raise SkillSecurityError(
                f"Skill directory '{validated_name}' escapes trusted skills root '{root}'"
            ) from exc

        if resolved_dir.parent != root or resolved_dir.name != validated_name:
            raise SkillSecurityError(
                f"Skill directory '{validated_name}' resolved outside direct root children"
            )

        _scan_skill_directory(candidate, resolved_dir, validated_name)

        try:
            entries = set(os.listdir(candidate))
        except OSError as exc:
            raise SkillNotFoundError(
                f"Could not list skill directory '{candidate}': {exc}"
            ) from exc

        skill_md = candidate / "SKILL.md"
        if "SKILL.md" not in entries or not skill_md.exists() or not skill_md.is_file():
            raise SkillNotFoundError(
                f"Skill '{validated_name}' is missing required SKILL.md in {candidate}"
            )

        try:
            raw_content = skill_md.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise SkillContractError(
                f"Skill '{validated_name}' SKILL.md is not valid UTF-8: {exc}"
            ) from exc

        content_hash = compute_skill_content_hash(raw_content)
        raw_meta, body = parse_skill_markdown(raw_content)
        contract = validate_skill_contract(raw_meta)

        if contract.name != validated_name:
            raise SkillContractError(
                f"Skill contract name '{contract.name}' does not match directory name '{validated_name}'"
            )

        effective_registry = registry if registry is not None else self.registry
        effective_agent_tools = (
            agent_allowed_tools
            if agent_allowed_tools is not None
            else self.agent_allowed_tools
        )
        effective_role = agent_role if agent_role is not None else self.agent_role

        if (
            effective_registry is not None
            or effective_agent_tools is not None
            or effective_role is not None
        ):
            validate_skill_permissions(
                contract,
                registry=effective_registry,
                agent_allowed_tools=effective_agent_tools,
                agent_role=effective_role,
            )

        pinned_version = _resolve_pinned_version(contract, content_hash)
        source_path = f"skills/{validated_name}/SKILL.md"

        return LoadedSkill(
            contract=contract,
            version=pinned_version,
            content_hash=content_hash,
            body=body,
            source_path=source_path,
        )

    load_skill = load

    def list_skills(self) -> list[str]:
        """Return sorted directory names for all candidate skills under `skills_root`."""
        root = self._resolve_root()
        names: list[str] = []
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if entry.name.startswith("."):
                continue
            if _is_reparse_or_link(entry):
                continue
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                names.append(entry.name)
        return names

    def load_all(
        self,
        *,
        registry: Any | None = None,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> dict[str, LoadedSkill]:
        """Load and validate every skill found in `skills_root`."""
        return {
            name: self.load(
                name,
                registry=registry,
                agent_allowed_tools=agent_allowed_tools,
                agent_role=agent_role,
            )
            for name in self.list_skills()
        }

    def scoped_registry(
        self,
        skill: LoadedSkill | SkillContract | str,
        registry: Any,
        *,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> SkillScopedRegistry:
        """Create a `SkillScopedRegistry` for a loaded skill (loading it first if a name is given)."""
        effective_agent_tools = (
            agent_allowed_tools
            if agent_allowed_tools is not None
            else self.agent_allowed_tools
        )
        effective_role = agent_role if agent_role is not None else self.agent_role
        loaded = (
            self.load(
                skill,
                registry=registry,
                agent_allowed_tools=effective_agent_tools,
                agent_role=effective_role,
            )
            if isinstance(skill, str)
            else skill
        )
        return SkillScopedRegistry.from_skill(
            registry,
            loaded,
            agent_allowed_tools=effective_agent_tools,
            agent_role=effective_role,
        )


def load_skill(
    skill_name: str,
    *,
    skills_root: str | Path | None = None,
    registry: Any | None = None,
    agent_allowed_tools: Collection[str] | None = None,
    agent_role: str | None = None,
) -> LoadedSkill:
    """Convenience function to load and validate a single skill by name."""
    loader = SkillLoader(
        skills_root=skills_root,
        registry=registry,
        agent_allowed_tools=agent_allowed_tools,
        agent_role=agent_role,
    )
    return loader.load(skill_name)
