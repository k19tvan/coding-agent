"""T04 Skills Framework: contracts, fail-closed loader, tool permission gates, and prompt boundaries."""

from __future__ import annotations

from agent_system.skills.contracts import (
    CONTENT_HASH_RE,
    REQUIRED_SKILL_FIELDS,
    SKILL_NAME_RE,
    TOOL_NAME_RE,
    LoadedSkill,
    SkillContract,
    SkillContractError,
    SkillError,
    SkillExample,
    SkillIOField,
    SkillNotFoundError,
    SkillPermissionError,
    SkillSecurityError,
    validate_skill_contract,
)
from agent_system.skills.loader import (
    DEFAULT_SKILLS_ROOT,
    FORBIDDEN_EXTENSIONS,
    SkillLoader,
    UniqueKeySafeLoader,
    compute_skill_content_hash,
    load_skill,
    parse_skill_markdown,
)
from agent_system.skills.permissions import (
    ROLE_TOOL_POLICIES,
    SkillScopedRegistry,
    extract_registry_tools,
    validate_skill_permissions,
)
from agent_system.skills.prompt_boundary import (
    MAX_SKILL_BODY_CHARS,
    MAX_SKILL_PROMPT_CHARS,
    PROTECTED_DATA_TAGS,
    SKILL_CONTRACT_TAG,
    neutralize_skill_delimiters,
    render_skill_prompt_block,
)

__all__ = [
    "CONTENT_HASH_RE",
    "DEFAULT_SKILLS_ROOT",
    "FORBIDDEN_EXTENSIONS",
    "LoadedSkill",
    "MAX_SKILL_BODY_CHARS",
    "MAX_SKILL_PROMPT_CHARS",
    "PROTECTED_DATA_TAGS",
    "REQUIRED_SKILL_FIELDS",
    "ROLE_TOOL_POLICIES",
    "SKILL_CONTRACT_TAG",
    "SKILL_NAME_RE",
    "SkillContract",
    "SkillContractError",
    "SkillError",
    "SkillExample",
    "SkillIOField",
    "SkillLoader",
    "SkillNotFoundError",
    "SkillPermissionError",
    "SkillScopedRegistry",
    "SkillSecurityError",
    "TOOL_NAME_RE",
    "UniqueKeySafeLoader",
    "compute_skill_content_hash",
    "extract_registry_tools",
    "load_skill",
    "neutralize_skill_delimiters",
    "parse_skill_markdown",
    "render_skill_prompt_block",
    "validate_skill_contract",
    "validate_skill_permissions",
]
