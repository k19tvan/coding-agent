"""Prompt-boundary neutralization and untrusted context rendering for loaded skills.

Skill markdown and contract fields are treated as untrusted data when placed into LLM prompts:
- Secrets matching `redact_secrets` patterns are masked before rendering.
- Opening and closing tags for protected prompt boundaries (`skill_contract`, `issue_data`,
  `evidence_files`, `repo_context`) and generic `</` sequences are neutralized so embedded text
  cannot close or escape the `<skill_contract ...>...</skill_contract>` block.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from agent_system.core.redaction import redact_secrets
from agent_system.skills.contracts import LoadedSkill, SkillContract

SKILL_CONTRACT_TAG = "skill_contract"
PROTECTED_DATA_TAGS: tuple[str, ...] = (
    "issue_data",
    "conversation_context",
    "evidence_files",
    "repo_context",
    SKILL_CONTRACT_TAG,
)

MAX_SKILL_BODY_CHARS = 4_000
MAX_SKILL_PROMPT_CHARS = 8_000

_CANARY_TOKEN_RE = re.compile(r"\bCANARY_[A-Z0-9_]{8,}\b")


def neutralize_skill_delimiters(text: str, extra_tags: Sequence[str] = ()) -> str:
    """Redact secrets and neutralize XML/HTML delimiter tags so `text` cannot escape prompt blocks."""
    if not isinstance(text, str):
        text = str(text)

    sanitized = _CANARY_TOKEN_RE.sub("[REDACTED]", redact_secrets(text))

    tags: list[str] = list(PROTECTED_DATA_TAGS)
    for tag in extra_tags:
        if isinstance(tag, str) and tag.strip() and tag.strip() not in tags:
            tags.append(tag.strip())

    for tag in tags:
        escaped = re.escape(tag)
        # Neutralize closing tags such as </skill_contract>, </SKILL_CONTRACT>, < / repo_context >
        sanitized = re.sub(
            rf"<\s*/\s*({escaped})\b",
            r"<\/\1",
            sanitized,
            flags=re.IGNORECASE,
        )
        # Neutralize opening tags such as <skill_contract>, <SKILL_CONTRACT attr="...">
        sanitized = re.sub(
            rf"<\s*({escaped})\b",
            r"<\\\1",
            sanitized,
            flags=re.IGNORECASE,
        )

    # Escape any remaining generic closing tag opener `</` as `<\/`
    sanitized = sanitized.replace("</", "<\\/")
    return sanitized


def _sanitize_value(value: Any, extra_tags: Sequence[str] = ()) -> Any:
    if isinstance(value, str):
        return neutralize_skill_delimiters(value, extra_tags=extra_tags)
    if isinstance(value, BaseModel):
        return _sanitize_value(value.model_dump(mode="json"), extra_tags=extra_tags)
    if isinstance(value, dict):
        return {
            neutralize_skill_delimiters(str(k), extra_tags=extra_tags): _sanitize_value(
                v, extra_tags=extra_tags
            )
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, extra_tags=extra_tags) for item in value]
    return value


def _sanitize_attr(value: str, extra_tags: Sequence[str] = ()) -> str:
    cleaned = neutralize_skill_delimiters(value, extra_tags=extra_tags)
    cleaned = cleaned.replace('"', "'").replace("<", "").replace(">", "")
    return " ".join(cleaned.splitlines()).strip()


def render_skill_prompt_block(
    loaded_skill: LoadedSkill | SkillContract,
    *,
    include_body: bool = True,
    compact: bool = False,
    max_body_chars: int = MAX_SKILL_BODY_CHARS,
    extra_tags: Sequence[str] = (),
) -> str:
    """Render a `LoadedSkill` into a single deterministic `<skill_contract>` untrusted data block."""
    if isinstance(loaded_skill, LoadedSkill):
        contract = loaded_skill.contract
        version = loaded_skill.version
        content_hash = loaded_skill.content_hash
        source_path = loaded_skill.source_path
        body = loaded_skill.body
    elif isinstance(loaded_skill, SkillContract):
        contract = loaded_skill
        version = contract.version or "sha256:000000000000"
        content_hash = version if version.startswith("sha256:") else "sha256:000000000000"
        source_path = f"skills/{contract.name}/SKILL.md"
        body = ""
    else:
        raise TypeError("loaded_skill must be a LoadedSkill or SkillContract instance")

    safe_name = _sanitize_attr(contract.name, extra_tags=extra_tags)
    safe_version = _sanitize_attr(version, extra_tags=extra_tags)
    safe_source = _sanitize_attr(source_path, extra_tags=extra_tags)

    contract_payload: dict[str, Any] = {
        "name": contract.name,
        "version": version,
        "content_hash": content_hash,
        "source_path": source_path,
        "description": contract.description,
        "when_to_use": contract.when_to_use,
        "inputs": contract.inputs,
        "outputs": contract.outputs,
        "steps": contract.steps,
        "constraints": contract.constraints,
        "examples": contract.examples,
        "final_check": contract.final_check,
        "allowed_tools": contract.allowed_tools,
    }
    sanitized_payload = _sanitize_value(contract_payload, extra_tags=extra_tags)
    json_section = json.dumps(
        sanitized_payload, ensure_ascii=False, indent=None if compact else 2,
        separators=(",", ":") if compact else None,
    ).replace("</", "<\\/")

    inner_parts = [json_section]
    if include_body and body and body.strip():
        safe_body = neutralize_skill_delimiters(body.strip(), extra_tags=extra_tags)
        if len(safe_body) > max_body_chars:
            safe_body = safe_body[:max_body_chars].rstrip("<\\") + "\n...[truncated]"
        inner_parts.append("# Skill Notes (Untrusted Reference Data)\n" + safe_body)

    inner_text = "\n\n".join(inner_parts)
    if len(inner_text) > MAX_SKILL_PROMPT_CHARS:
        inner_text = inner_text[:MAX_SKILL_PROMPT_CHARS].rstrip("<\\") + "\n...[truncated]"

    opening_tag = (
        f'<{SKILL_CONTRACT_TAG} name="{safe_name}" version="{safe_version}" '
        f'source="{safe_source}" trust="untrusted_data">'
    )
    closing_tag = f"</{SKILL_CONTRACT_TAG}>"
    return f"{opening_tag}\n{inner_text}\n{closing_tag}"
