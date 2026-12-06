"""Pydantic schemas for Python public API snapshots and diffs (shared by T14 and T15).

Pure AST metadata models: no target code is imported or executed.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ParameterKind = Literal["posonly", "pos_or_kw", "vararg", "kwonly", "kwarg"]
DecoratorKind = Literal["staticmethod", "classmethod", "property", "abstractmethod", "other"]
ModuleParseStatus = Literal[
    "parsed",
    "syntax_error",
    "unsupported_language",
    "missing_blob",
    "binary_or_unparseable",
]
APIChangeType = Literal[
    "removed_symbol",
    "added_symbol",
    "renamed_symbol",
    "incompatible_signature_change",
    "compatible_signature_change",
    "async_sync_change",
    "export_removed",
    "export_added",
    "module_removed",
    "module_renamed",
    "indeterminate",
]
APIChangeClassification = Literal["breaking", "non_breaking", "unknown"]
APISymbolKind = Literal["function", "class", "method", "property", "export", "module"]


class ParameterSpec(BaseModel):
    """Normalized AST parameter metadata for a Python function or method."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    kind: ParameterKind
    required: bool
    default_repr: str | None = None
    annotation: str | None = None


class CallableSignature(BaseModel):
    """Normalized AST signature of a public function or class method."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    qualname: str = Field(..., min_length=1)
    is_async: bool = False
    decorator_kinds: list[DecoratorKind] = Field(default_factory=list)
    parameters: list[ParameterSpec] = Field(default_factory=list)
    return_annotation: str | None = None
    lineno: int = Field(default=1, ge=1)
    body_fingerprint: str = Field(
        default="",
        description="Normalized AST structural hash of function body for rename detection",
    )

    def format_signature(self) -> str:
        """Render a human-readable signature string."""
        prefix = "async def " if self.is_async else "def "
        posonly = [p for p in self.parameters if p.kind == "posonly"]
        pos_or_kw = [p for p in self.parameters if p.kind == "pos_or_kw"]
        vararg = next((p for p in self.parameters if p.kind == "vararg"), None)
        kwonly = [p for p in self.parameters if p.kind == "kwonly"]
        kwarg = next((p for p in self.parameters if p.kind == "kwarg"), None)

        def _fmt(p: ParameterSpec) -> str:
            base = p.name
            if p.kind == "vararg":
                base = f"*{p.name}"
            elif p.kind == "kwarg":
                base = f"**{p.name}"
            if p.annotation:
                base += f": {p.annotation}"
            if p.default_repr is not None:
                base += f" = {p.default_repr}"
            return base

        parts: list[str] = []
        if posonly:
            parts.extend(_fmt(p) for p in posonly)
            parts.append("/")
        parts.extend(_fmt(p) for p in pos_or_kw)
        if vararg is not None:
            parts.append(_fmt(vararg))
        elif kwonly:
            parts.append("*")
        parts.extend(_fmt(p) for p in kwonly)
        if kwarg is not None:
            parts.append(_fmt(kwarg))

        ret = f" -> {self.return_annotation}" if self.return_annotation else ""
        return f"{prefix}{self.qualname}({', '.join(parts)}){ret}"


class ClassPublicAPI(BaseModel):
    """Public surface of a Python class."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    qualname: str = Field(..., min_length=1)
    bases: list[str] = Field(default_factory=list)
    init_signature: CallableSignature | None = None
    methods: dict[str, CallableSignature] = Field(default_factory=dict)
    properties: list[str] = Field(default_factory=list)
    lineno: int = Field(default=1, ge=1)


class ModuleAPISnapshot(BaseModel):
    """Public API snapshot of one file/module."""

    model_config = ConfigDict(extra="forbid")

    file_path: str = Field(..., min_length=1)
    module_name: str = Field(..., min_length=1)
    status: ModuleParseStatus = "parsed"
    all_exports: list[str] | None = Field(
        default=None,
        description="Static string list from __all__ when resolvable; None when __all__ is absent",
    )
    dynamic_all: bool = Field(
        default=False,
        description="True when __all__ is dynamically constructed or mutated",
    )
    functions: dict[str, CallableSignature] = Field(default_factory=dict)
    classes: dict[str, ClassPublicAPI] = Field(default_factory=dict)
    constants: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class PublicAPISnapshot(BaseModel):
    """Collection of module API snapshots keyed by normalized POSIX file path."""

    model_config = ConfigDict(extra="forbid")

    modules: dict[str, ModuleAPISnapshot] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class APIChangeItem(BaseModel):
    """One detected public API change or indeterminate condition."""

    model_config = ConfigDict(extra="forbid")

    change_type: APIChangeType
    classification: APIChangeClassification
    symbol: str = Field(..., min_length=1)
    symbol_kind: APISymbolKind
    file_path: str = Field(..., min_length=1)
    old_file_path: str | None = None
    before_signature: str | None = None
    after_signature: str | None = None
    reason: str = Field(..., min_length=1)
    evidence_refs: list[str] = Field(default_factory=list)


class PublicAPIDiff(BaseModel):
    """Structured comparison between before and after PublicAPISnapshots."""

    model_config = ConfigDict(extra="forbid")

    has_breaking_changes: bool = False
    has_unknown_changes: bool = False
    breaking_changes: list[APIChangeItem] = Field(default_factory=list)
    non_breaking_changes: list[APIChangeItem] = Field(default_factory=list)
    unknown_changes: list[APIChangeItem] = Field(default_factory=list)
    summary: str = ""
