from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from agent_system.skills import neutralize_skill_delimiters


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    file: str = Field(min_length=1)
    line: int = Field(ge=1)
    severity: Literal["low", "medium", "high", "critical"]
    rule: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,63}$")
    message: str = Field(min_length=1, max_length=1500)
    suggestion: str = Field(min_length=1, max_length=1500)


class ReviewReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    verdict: Literal["approve", "request_changes"]
    findings: list[Finding] = Field(max_length=256)

    @model_validator(mode="after")
    def validate_evidence(self, info: ValidationInfo):
        if self.verdict == "request_changes" and not self.findings:
            raise ValueError("A change request needs a cited finding")
        if info.context is None:
            return self
        anchors = info.context["anchors"]
        valid = {}
        for finding in self.findings:
            if finding.line in anchors.get(finding.file, set()):
                key = (finding.file, finding.line, finding.rule)
                valid.setdefault(key, finding.model_copy(update={
                    "message": neutralize_skill_delimiters(finding.message),
                    "suggestion": neutralize_skill_delimiters(finding.suggestion),
                }))
        self.findings = list(valid.values())
        self.verdict = "request_changes" if valid else "approve"
        return self
