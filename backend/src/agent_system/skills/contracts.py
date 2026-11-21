"""Pydantic data contracts and exception hierarchy for the Skills Framework.

All skill contracts follow a fail-closed validation model:
- Unknown fields are rejected (`extra="forbid"`).
- Required fields cannot be omitted, empty, whitespace-only, or wrong-typed.
- Tool names and skill names must match strict identifier patterns.
- Floating versions such as `"latest"` are rejected.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agent_system.core.redaction import redact_secrets

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CONTENT_HASH_RE = re.compile(r"^sha256:[0-9a-f]{12,64}$")
_CANARY_TOKEN_RE = re.compile(r"\bCANARY_[A-Z0-9_]{8,}\b")
MAX_CONTRACT_DEPTH = 32
MAX_CONTRACT_NODES = 2_000
FLOATING_VERSION_LABELS: frozenset[str] = frozenset({
    "latest",
    "unverified",
    "head",
    "main",
    "master",
    "trunk",
})

REQUIRED_SKILL_FIELDS: tuple[str, ...] = (
    "name",
    "description",
    "when_to_use",
    "inputs",
    "outputs",
    "steps",
    "constraints",
    "examples",
    "final_check",
    "allowed_tools",
)


class SkillError(ValueError):
    """Base exception for all skill framework errors."""


class SkillNotFoundError(SkillError):
    """Raised when a skill directory or its SKILL.md file does not exist."""


class SkillContractError(SkillError):
    """Raised when a skill's YAML front matter or contract fields are invalid."""


class SkillSecurityError(SkillError):
    """Raised when a skill violates path traversal, symlink/reparse, or script/binary rules."""


class SkillPermissionError(SkillError):
    """Raised when a skill requests or calls tools outside its permitted tool set."""


def _require_non_empty_str(value: Any, field_name: str, *, min_non_ws: int = 1) -> str:
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"'{field_name}' cannot be empty or whitespace")
    non_ws_len = len(re.sub(r"\s+", "", stripped))
    if non_ws_len < min_non_ws:
        raise ValueError(
            f"'{field_name}' must contain at least {min_non_ws} non-whitespace character(s)"
        )
    return stripped


def _validate_non_empty_str_or_list(value: Any, field_name: str) -> str | list[str]:
    if isinstance(value, str):
        return _require_non_empty_str(value, field_name)
    if isinstance(value, list):
        if not value:
            raise ValueError(f"'{field_name}' list cannot be empty")
        cleaned: list[str] = []
        for idx, item in enumerate(value):
            cleaned.append(_require_non_empty_str(item, f"{field_name}[{idx}]"))
        return cleaned
    raise ValueError(f"'{field_name}' must be a non-empty string or non-empty list of strings")


def _sanitize_error_label(label: str) -> str:
    """Redact secrets and canary tokens before placing user-controlled keys into error messages."""
    return _CANARY_TOKEN_RE.sub("[REDACTED]", redact_secrets(label))[:120]


def _check_acyclic_and_bounds(
    value: Any,
    field_name: str = "contract",
    *,
    _active: set[int] | None = None,
    _depth: int = 0,
    _counter: list[int] | None = None,
) -> None:
    """Reject cyclic object graphs and excessive nesting depth or node count before validation."""
    active = _active if _active is not None else set()
    counter = _counter if _counter is not None else [0]
    safe_field = _sanitize_error_label(field_name)

    counter[0] += 1
    if counter[0] > MAX_CONTRACT_NODES:
        raise SkillContractError(
            f"Skill contract structure exceeds maximum size ({MAX_CONTRACT_NODES} nodes) in '{safe_field}'"
        )
    if _depth > MAX_CONTRACT_DEPTH:
        raise SkillContractError(
            f"Skill contract structure exceeds maximum nesting depth ({MAX_CONTRACT_DEPTH}) in '{safe_field}'"
        )

    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in active:
            raise SkillContractError(
                f"Cyclic reference detected in skill contract field '{safe_field}'"
            )
        active.add(obj_id)
        try:
            for raw_k, raw_v in value.items():
                _check_acyclic_and_bounds(
                    raw_k,
                    f"{safe_field}.<key>",
                    _active=active,
                    _depth=_depth + 1,
                    _counter=counter,
                )
                safe_k = _sanitize_error_label(raw_k) if isinstance(raw_k, str) and raw_k else ""
                key_label = f"{safe_field}.{safe_k}" if safe_k else f"{safe_field}.<value>"
                _check_acyclic_and_bounds(
                    raw_v,
                    key_label,
                    _active=active,
                    _depth=_depth + 1,
                    _counter=counter,
                )
        finally:
            active.discard(obj_id)
    elif isinstance(value, (list, tuple, set, frozenset)):
        obj_id = id(value)
        if obj_id in active:
            raise SkillContractError(
                f"Cyclic reference detected in skill contract field '{safe_field}'"
            )
        active.add(obj_id)
        try:
            for idx, item in enumerate(value):
                _check_acyclic_and_bounds(
                    item,
                    f"{safe_field}[{idx}]",
                    _active=active,
                    _depth=_depth + 1,
                    _counter=counter,
                )
        finally:
            active.discard(obj_id)


def _validate_non_empty_mapping(mapping: Mapping[Any, Any], field_name: str) -> dict[str, Any]:
    _check_acyclic_and_bounds(mapping, field_name)
    if not mapping:
        raise ValueError(f"'{field_name}' mapping cannot be empty")
    normalized: dict[str, Any] = {}
    for raw_key, raw_val in mapping.items():
        key = _require_non_empty_str(raw_key, f"{field_name} key")
        if raw_val is None:
            raise ValueError(f"'{field_name}.{key}' cannot be null/empty")
        if isinstance(raw_val, str):
            normalized[key] = _require_non_empty_str(raw_val, f"{field_name}.{key}")
        elif isinstance(raw_val, Mapping):
            normalized[key] = _validate_non_empty_mapping(raw_val, f"{field_name}.{key}")
        elif isinstance(raw_val, list):
            if not raw_val:
                raise ValueError(f"'{field_name}.{key}' list cannot be empty")
            normalized[key] = [
                _require_non_empty_str(v, f"{field_name}.{key}[]")
                if isinstance(v, str)
                else (
                    _validate_non_empty_mapping(v, f"{field_name}.{key}[]")
                    if isinstance(v, Mapping)
                    else v
                )
                for v in raw_val
            ]
            if any(v is None for v in normalized[key]):
                raise ValueError(f"'{field_name}.{key}' list cannot contain null values")
        elif isinstance(raw_val, (bool, int, float)):
            normalized[key] = raw_val
        else:
            raise ValueError(f"Unsupported value type in '{field_name}.{key}'")
    return normalized


class SkillIOField(BaseModel):
    """Structured input or output parameter definition for a skill."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Parameter name")
    type: str = Field(default="str", description="Parameter type name")
    description: str = Field(..., description="Human-readable description of the parameter")
    required: bool = Field(default=True, description="Whether the parameter is required")

    @field_validator("name", "type", "description", mode="before")
    @classmethod
    def _validate_text_fields(cls, value: Any, info: Any) -> str:
        return _require_non_empty_str(value, str(info.field_name))

    @field_validator("required", mode="before")
    @classmethod
    def _validate_required_bool(cls, value: Any) -> bool:
        if not isinstance(value, bool):
            raise ValueError("'required' must be a boolean")
        return value


class SkillExample(BaseModel):
    """Structured usage example for a skill contract."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, description="Optional short example title")
    input: dict[str, Any] | str = Field(..., description="Example input payload or text")
    output: dict[str, Any] | str = Field(..., description="Example output payload or text")
    notes: str | None = Field(default=None, description="Optional notes on the example")

    @field_validator("title", "notes", mode="before")
    @classmethod
    def _validate_optional_text(cls, value: Any, info: Any) -> str | None:
        if value is None:
            return None
        return _require_non_empty_str(value, str(info.field_name))

    @field_validator("input", "output", mode="before")
    @classmethod
    def _validate_io_payload(cls, value: Any, info: Any) -> dict[str, Any] | str:
        field_name = str(info.field_name)
        if isinstance(value, str):
            return _require_non_empty_str(value, field_name)
        if isinstance(value, Mapping):
            return _validate_non_empty_mapping(value, field_name)
        raise ValueError(f"'{field_name}' must be a non-empty dict or non-empty string")


def _validate_io_collection(
    value: Any, field_name: str
) -> list[SkillIOField | dict[str, Any] | str] | dict[str, Any]:
    _check_acyclic_and_bounds(value, field_name)
    if isinstance(value, list):
        if not value:
            raise ValueError(f"'{field_name}' list cannot be empty")
        normalized_list: list[SkillIOField | dict[str, Any] | str] = []
        for idx, item in enumerate(value):
            item_label = f"{field_name}[{idx}]"
            if isinstance(item, SkillIOField):
                normalized_list.append(item)
            elif isinstance(item, str):
                normalized_list.append(_require_non_empty_str(item, item_label))
            elif isinstance(item, Mapping):
                if not item:
                    raise ValueError(f"'{item_label}' dict cannot be empty")
                keys = set(item.keys())
                if "name" in keys or "description" in keys:
                    if keys <= {"name", "type", "description", "required"} and (
                        "name" in keys and "description" in keys
                    ):
                        normalized_list.append(SkillIOField.model_validate(dict(item)))
                    elif "name" in keys and "description" not in keys and keys <= {
                        "name",
                        "type",
                        "description",
                        "required",
                    }:
                        raise ValueError(
                            f"'{item_label}' is missing required 'description' field"
                        )
                    else:
                        normalized_list.append(_validate_non_empty_mapping(item, item_label))
                else:
                    normalized_list.append(_validate_non_empty_mapping(item, item_label))
            else:
                raise ValueError(
                    f"'{item_label}' must be a SkillIOField, non-empty dict, or non-empty string"
                )
        return normalized_list

    if isinstance(value, Mapping):
        if not value:
            raise ValueError(f"'{field_name}' dict cannot be empty")
        normalized_dict: dict[str, Any] = {}
        for raw_key, raw_val in value.items():
            key = _require_non_empty_str(raw_key, f"{field_name} key")
            if isinstance(raw_val, SkillIOField):
                normalized_dict[key] = raw_val
            elif isinstance(raw_val, str):
                normalized_dict[key] = _require_non_empty_str(raw_val, f"{field_name}.{key}")
            elif isinstance(raw_val, Mapping):
                normalized_dict[key] = _validate_non_empty_mapping(raw_val, f"{field_name}.{key}")
            else:
                raise ValueError(
                    f"'{field_name}.{key}' must be a non-empty string or non-empty mapping"
                )
        return normalized_dict

    raise ValueError(f"'{field_name}' must be a non-empty list or non-empty dict")


class SkillContract(BaseModel):
    """Validated front-matter contract of a SKILL.md specification."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Unique snake_case/kebab-case skill identifier")
    description: str = Field(..., description="Concise summary of the skill's purpose")
    when_to_use: str | list[str] = Field(
        ..., description="Conditions under which the agent should invoke this skill"
    )
    inputs: list[SkillIOField | dict[str, Any] | str] | dict[str, Any] = Field(
        ..., description="Inputs required by the skill"
    )
    outputs: list[SkillIOField | dict[str, Any] | str] | dict[str, Any] = Field(
        ..., description="Outputs produced by the skill"
    )
    steps: list[str] = Field(..., description="Ordered procedural steps for the skill")
    constraints: list[str] = Field(..., description="Guardrails and invariants for the skill")
    examples: list[SkillExample | dict[str, Any] | str] = Field(
        ..., description="Concrete input/output examples"
    )
    final_check: str | list[str] = Field(
        ..., description="Verification checklist before returning the skill output"
    )
    allowed_tools: list[str] = Field(
        ..., description="Explicit allowlist of tools the skill may call"
    )
    version: str | None = Field(
        default=None,
        description="Optional explicit semantic version; pinned with content hash on load",
    )

    @model_validator(mode="before")
    @classmethod
    def _validate_structure_bounds(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            _check_acyclic_and_bounds(data, "contract")
        return data

    @field_validator("name", mode="before")
    @classmethod
    def _validate_name(cls, value: Any) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError("'name' must be a non-empty string")
        if not SKILL_NAME_RE.fullmatch(value):
            raise ValueError(
                f"Invalid skill name '{value}': must match {SKILL_NAME_RE.pattern}"
            )
        return value

    @field_validator("description", mode="before")
    @classmethod
    def _validate_description(cls, value: Any) -> str:
        return _require_non_empty_str(value, "description", min_non_ws=5)

    @field_validator("when_to_use", mode="before")
    @classmethod
    def _validate_when_to_use(cls, value: Any) -> str | list[str]:
        return _validate_non_empty_str_or_list(value, "when_to_use")

    @field_validator("inputs", mode="before")
    @classmethod
    def _validate_inputs(
        cls, value: Any
    ) -> list[SkillIOField | dict[str, Any] | str] | dict[str, Any]:
        return _validate_io_collection(value, "inputs")

    @field_validator("outputs", mode="before")
    @classmethod
    def _validate_outputs(
        cls, value: Any
    ) -> list[SkillIOField | dict[str, Any] | str] | dict[str, Any]:
        return _validate_io_collection(value, "outputs")

    @field_validator("steps", "constraints", mode="before")
    @classmethod
    def _validate_string_list(cls, value: Any, info: Any) -> list[str]:
        field_name = str(info.field_name)
        if not isinstance(value, list):
            raise ValueError(f"'{field_name}' must be a list of non-empty strings")
        if not value:
            raise ValueError(f"'{field_name}' must contain at least 1 item")
        return [_require_non_empty_str(item, f"{field_name}[{idx}]") for idx, item in enumerate(value)]

    @field_validator("examples", mode="before")
    @classmethod
    def _validate_examples(
        cls, value: Any
    ) -> list[SkillExample | dict[str, Any] | str]:
        if not isinstance(value, list):
            raise ValueError("'examples' must be a non-empty list")
        if not value:
            raise ValueError("'examples' must contain at least 1 example")
        validated: list[SkillExample | dict[str, Any] | str] = []
        for idx, item in enumerate(value):
            if isinstance(item, SkillExample):
                validated.append(item)
            elif isinstance(item, str):
                validated.append(_require_non_empty_str(item, f"examples[{idx}]"))
            elif isinstance(item, Mapping):
                if not item:
                    raise ValueError(f"'examples[{idx}]' dict cannot be empty")
                if "input" not in item or "output" not in item:
                    raise ValueError(
                        f"'examples[{idx}]' dict must include non-empty 'input' and 'output' keys"
                    )
                validated.append(SkillExample.model_validate(dict(item)))
            else:
                raise ValueError(
                    f"'examples[{idx}]' must be a SkillExample, dict with input/output, or non-empty string"
                )
        return validated

    @field_validator("final_check", mode="before")
    @classmethod
    def _validate_final_check(cls, value: Any) -> str | list[str]:
        return _validate_non_empty_str_or_list(value, "final_check")

    @field_validator("allowed_tools", mode="before")
    @classmethod
    def _validate_allowed_tools(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("'allowed_tools' must be a list of tool name strings")
        if not value:
            raise ValueError("'allowed_tools' must contain at least 1 tool")
        cleaned: list[str] = []
        seen: set[str] = set()
        for idx, item in enumerate(value):
            if not isinstance(item, str) or not item:
                raise ValueError(f"'allowed_tools[{idx}]' must be a non-empty string")
            if not TOOL_NAME_RE.fullmatch(item):
                raise ValueError(
                    f"Invalid tool name '{item}' in allowed_tools: must match {TOOL_NAME_RE.pattern}"
                )
            if item in seen:
                raise ValueError(f"Duplicate tool '{item}' in allowed_tools")
            seen.add(item)
            cleaned.append(item)
        return cleaned

    @field_validator("version", mode="before")
    @classmethod
    def _validate_version(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("'version' must be a string when specified")
        stripped = value.strip()
        if not stripped:
            raise ValueError("'version' cannot be empty or whitespace")
        if stripped.lower() in FLOATING_VERSION_LABELS:
            raise ValueError(
                f"'version' cannot be floating label '{stripped}'; skills must use a pinned version or hash"
            )
        if any(ch.isspace() or ord(ch) < 32 for ch in stripped):
            raise ValueError("'version' cannot contain whitespace or control characters")
        if stripped.lower().startswith("sha256:") and not CONTENT_HASH_RE.fullmatch(stripped):
            raise ValueError(
                f"Invalid sha256 version '{stripped}': expected 'sha256:<12-64 lowercase hex chars>'"
            )
        return stripped


class LoadedSkill(BaseModel):
    """A validated skill loaded from disk together with its pinned version and markdown body."""

    model_config = ConfigDict(extra="forbid")

    contract: SkillContract = Field(..., description="Validated skill contract metadata")
    version: str = Field(..., description="Pinned version identifier (never 'latest')")
    content_hash: str = Field(..., description="Deterministic sha256:<12-hex> hash of SKILL.md")
    body: str = Field(default="", description="Markdown body following the YAML front matter")
    source_path: str = Field(..., description="Normalized POSIX relative path to SKILL.md")

    @field_validator("version", mode="before")
    @classmethod
    def _validate_pinned_version(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("'version' must be a string")
        stripped = value.strip()
        if not stripped:
            raise ValueError("'version' cannot be empty")
        if stripped.lower() in FLOATING_VERSION_LABELS:
            raise ValueError(f"'version' cannot be floating label '{stripped}'")
        if any(ch.isspace() or ord(ch) < 32 for ch in stripped):
            raise ValueError("'version' cannot contain whitespace or control characters")
        return stripped

    @field_validator("content_hash", mode="before")
    @classmethod
    def _validate_content_hash(cls, value: Any) -> str:
        if not isinstance(value, str) or not CONTENT_HASH_RE.fullmatch(value):
            raise ValueError(
                f"Invalid content_hash '{value}': expected 'sha256:<12-64 lowercase hex chars>'"
            )
        return value

    @field_validator("source_path", mode="before")
    @classmethod
    def _validate_source_path(cls, value: Any) -> str:
        path_str = _require_non_empty_str(value, "source_path")
        return path_str.replace("\\", "/")

    @property
    def name(self) -> str:
        return self.contract.name

    @property
    def allowed_tools(self) -> list[str]:
        return list(self.contract.allowed_tools)

    @property
    def description(self) -> str:
        return self.contract.description

    @property
    def when_to_use(self) -> str | list[str]:
        return self.contract.when_to_use

    @property
    def inputs(self) -> list[SkillIOField | dict[str, Any] | str] | dict[str, Any]:
        return self.contract.inputs

    @property
    def outputs(self) -> list[SkillIOField | dict[str, Any] | str] | dict[str, Any]:
        return self.contract.outputs

    @property
    def steps(self) -> list[str]:
        return list(self.contract.steps)

    @property
    def constraints(self) -> list[str]:
        return list(self.contract.constraints)

    @property
    def examples(self) -> list[SkillExample | dict[str, Any] | str]:
        return list(self.contract.examples)

    @property
    def final_check(self) -> str | list[str]:
        return self.contract.final_check


def validate_skill_contract(raw_metadata: Mapping[str, Any]) -> SkillContract:
    """Validate raw YAML front-matter dictionary into a `SkillContract` or raise `SkillContractError`."""
    if not isinstance(raw_metadata, Mapping) or not raw_metadata:
        raise SkillContractError("Skill front matter must be a non-empty YAML mapping")
    _check_acyclic_and_bounds(raw_metadata, "contract")
    try:
        return SkillContract.model_validate(dict(raw_metadata))
    except SkillContractError:
        raise
    except RecursionError as exc:
        raise SkillContractError("Cyclic or excessively deep structure in skill contract") from exc
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(loc) for loc in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
            for err in exc.errors()
        )
        raise SkillContractError(f"Invalid skill contract: {details}") from exc
    except (ValueError, TypeError) as exc:
        raise SkillContractError(f"Invalid skill contract: {exc}") from exc
