"""Shared source and decision contracts."""

from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from decision import Decision


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Citation(Record):
    source_id: str
    quote: str = ""
    visual: bool = False


class Draft(Record):
    decision: Decision
    summary: str
    citations: list[Citation]
    unresolved_issues: list[str]
    needs_review: bool

    @model_validator(mode="after")
    def check_decision(self) -> Any:
        """Enforce the required approval and refusal output invariants."""
        if not self.decision.reasons or any(
            not reason.strip() for reason in self.decision.reasons
        ):
            raise ValueError("A draft must contain non-empty reasons")
        if self.decision.decision == "approve" and not self.decision.conditions:
            raise ValueError("Approval requires conditions")
        if self.decision.decision == "refuse" and self.decision.conditions:
            raise ValueError("Refusal cannot contain conditions")
        return self
