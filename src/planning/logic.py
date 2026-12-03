"""Three-valued logic for reviewed applicability gates only."""

from enum import StrEnum
from typing import Any, Literal

from pydantic import model_validator

from planning.models import Citation, Record


class Truth(StrEnum):
    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"


class Logic(Record):
    op: Literal["atom", "all", "any", "not"]
    atom_id: str | None
    children: list["Logic"]
    citations: list[Citation]

    @model_validator(mode="after")
    def valid_shape(self) -> Any:
        """Reject malformed leaf, alternative and negation expressions."""
        if self.op == "atom":
            if not self.atom_id or self.children:
                raise ValueError("An atom has an identity and no children")
        elif self.atom_id is not None or not self.citations:
            raise ValueError(
                "A connector requires source quotations and no atom identity"
            )
        elif (self.op == "not" and len(self.children) != 1) or not self.children:
            raise ValueError("NOT requires one child; ALL/ANY require children")
        return self

    def leaves(self) -> set[str]:
        """Return every atom that must be answered for this expression."""
        return (
            {self.atom_id}
            if self.atom_id
            else set().union(*(c.leaves() for c in self.children))
        )

    def anchors(self) -> list[Citation]:
        """Collect exact source anchors for logical relationships."""
        return self.citations + [x for c in self.children for x in c.anchors()]


def evaluate_logic(expression: Logic, values: dict[str, Truth]) -> Truth:
    """Kleene logic: an untested alternative or exception never becomes false."""
    if expression.op == "atom":
        return Truth(values.get(expression.atom_id or "", Truth.UNKNOWN))
    results = [evaluate_logic(c, values) for c in expression.children]
    if expression.op == "not":
        return {
            Truth.TRUE: Truth.FALSE,
            Truth.FALSE: Truth.TRUE,
            Truth.UNKNOWN: Truth.UNKNOWN,
        }[results[0]]
    if expression.op == "all":
        return (
            Truth.FALSE
            if Truth.FALSE in results
            else Truth.UNKNOWN
            if Truth.UNKNOWN in results
            else Truth.TRUE
        )
    return (
        Truth.TRUE
        if Truth.TRUE in results
        else Truth.UNKNOWN
        if Truth.UNKNOWN in results
        else Truth.FALSE
    )
