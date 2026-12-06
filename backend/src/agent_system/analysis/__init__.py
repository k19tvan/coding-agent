"""Static code analysis helpers shared across subagents (T14 UC-09 and T15 UC-10)."""

from agent_system.analysis.contracts import (
    APIChangeClassification,
    APIChangeItem,
    APIChangeType,
    APISymbolKind,
    CallableSignature,
    ClassPublicAPI,
    DecoratorKind,
    ModuleAPISnapshot,
    ModuleParseStatus,
    ParameterKind,
    ParameterSpec,
    PublicAPIDiff,
    PublicAPISnapshot,
)

__all__ = [
    "APIChangeClassification",
    "APIChangeItem",
    "APIChangeType",
    "APISymbolKind",
    "CallableSignature",
    "ClassPublicAPI",
    "DecoratorKind",
    "ModuleAPISnapshot",
    "ModuleParseStatus",
    "ParameterKind",
    "ParameterSpec",
    "PublicAPIDiff",
    "PublicAPISnapshot",
    "public_api_diff",
    "public_api_snapshot",
    "snapshot_python_source",
]


def __getattr__(name: str):
    if name in {"public_api_diff", "public_api_snapshot", "snapshot_python_source"}:
        from agent_system.analysis import public_api

        return getattr(public_api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
