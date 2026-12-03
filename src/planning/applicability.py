"""Source-reviewed policy scope, separate from proposal compliance and retrieval."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field, model_validator

from planning.logic import Logic, Truth, evaluate_logic
from planning.models import Citation, Record
from planning.store import Store, digest, normalise

if TYPE_CHECKING:
    from planning.knowledge import (
        CaseFact,
        CaseKnowledge,
        PolicyKnowledge,
        PolicyRecord,
    )


# Explicit vocabulary for reviewed closed proposal classifications. Unexpected
# observations remain in the ledger but cannot prove a negative activity gate.
REVIEWED_ACTIVITY_TERMS = frozenset(
    {
        "housing_conversion",
        "housing_new",
        "housing_extension",
        "housing_alteration",
        "residential_access_alteration",
        "commercial_frontage_alteration",
        "shutter_removal",
        "occupancy_condition_removal",
        "hmo_creation",
        "hmo_conversion",
        "hmo_expansion",
        "traveller_site",
        "showpeople_site",
        "traveller_pitch_change",
        "public_offstreet_towncentre_carpark",
        "retail_use",
        "office_use",
        "leisure_use",
        "cultural_use",
        "tourist_use",
        "food_drink_use_creation",
        "food_drink_use_change",
        "food_drink_use_expansion",
        "advertisement",
        "community_facility_loss",
        "school_development",
        "indoor_recreation_development",
        "wind_turbine",
        "mineral_extraction",
        "borrow_pit",
        "incidental_mineral_extraction",
        "hydrocarbon_development",
        "mineral_site_restoration",
        "viability_obligations_relief",
        "viability_reassessment",
        "significant_hgv_generating_development",
        "lorry_parking_facility",
        "strategic_transport_infrastructure",
        "major_freight_generating_development",
    }
)


class ScopePredicate(Record):
    fact_key: str
    subject: str
    scenario: Literal["existing", "proposed", "historical", "unspecified"]
    basis: str = "unspecified"
    unit: str = ""
    operator: Literal["equals", "contains_any", "gte"]
    expected: bool | str | int | float | list[str]

    @property
    def mapped_designation(self) -> str | None:
        """Use the existing designation fact key for the name of the map layer."""
        if self.basis == "adopted_policies_map":
            return self.fact_key.rsplit(".", 1)[-1].replace("_", " ").title()
        return None


class ReviewFactFilter(Record):
    """Qualify a reminder from a shared fact without making a scope decision."""

    scenario: Literal["existing", "proposed", "historical", "unspecified"] | None = None
    minimum: float | None = None
    text_pattern: re.Pattern[str] | None = None
    ignore_pattern: re.Pattern[str] | None = None

    @model_validator(mode="after")
    def validate_ignore_pattern(self) -> "ReviewFactFilter":
        """An ignored phrase qualifies a text match."""
        if self.ignore_pattern is not None and self.text_pattern is None:
            raise ValueError("A reminder ignore pattern needs a text pattern")
        return self

    def matches(self, fact: "CaseFact") -> bool:
        """Look for the policy topic in the value, keeping unrelated clauses intact."""
        if self.scenario is not None and fact.scenario != self.scenario:
            return False
        value = fact.value
        if self.minimum is not None and (
            isinstance(value, bool) or not isinstance(value, int | float) or value < self.minimum
        ):
            return False
        if self.text_pattern is None:
            return True
        if not isinstance(value, str):
            return False
        text = normalise(value)
        if self.ignore_pattern is not None:
            text = self.ignore_pattern.sub(" ", text)
        return self.text_pattern.search(text) is not None


class ApplicabilityRule(Record):
    source_sha: str
    mode: Literal["assess", "reference"]
    condition: Logic | None = None
    predicates: dict[str, ScopePredicate] = Field(default_factory=dict)
    citations: list[Citation] = Field(min_length=1)
    review_note: str
    review_facts: list[str] = Field(default_factory=list)
    review_fact_filters: dict[str, ReviewFactFilter] = Field(default_factory=dict)
    review_on_scope_match: bool = False
    review_version: str = "source-applicability-v1"
    review_hash: str = ""

    @model_validator(mode="after")
    def complete_expression(self) -> Any:
        """Reject ambiguous or unbound executable scope expressions."""
        if (self.condition.leaves() if self.condition else set()) != set(
            self.predicates
        ):
            raise ValueError("Every applicability predicate must be bound exactly")
        if self.review_on_scope_match and (self.condition is None or self.mode != "assess"):
            raise ValueError("A scope-based reminder needs a reviewed assessment condition")
        if self.review_fact_filters.keys() - set(self.review_facts):
            raise ValueError("A reminder filter must qualify a linked fact type")
        return self

    def fingerprint(self) -> str:
        """Bind source review to the precise role, condition and original clauses."""
        excluded = {"review_hash"}
        if not self.review_facts:
            excluded.add("review_facts")
        if not self.review_fact_filters:
            excluded.add("review_fact_filters")
        if not self.review_on_scope_match:
            excluded.add("review_on_scope_match")
        return digest(
            json.dumps(
                self.model_dump(mode="json", exclude=excluded), sort_keys=True
            )
        )


def _supports_mapped_designation(quote: str, designation: str, included: bool) -> bool:
    """Only credit an explicit, unambiguous relation to the named designation."""
    layer = re.escape(normalise(designation))
    positions = re.findall(
        rf"\b((?:not )?(?:outside(?: of)?|outwith|within|inside|in)) "
        rf"(?:the |a |an |any )?(?:mapped |designated )*{layer}\b",
        normalise(quote),
    )
    return {position in {"within", "inside", "in"} for position in positions if not position.startswith(("not outside", "not outwith"))} == {included}


def evaluate_predicate(term: ScopePredicate, case: "CaseKnowledge") -> Truth:
    """Only equally scoped, established observations can make a necessary gate false."""
    facts = [
        f
        for f in case.matching(
            term.fact_key,
            subject=term.subject,
            scenario=term.scenario,
            basis=term.basis,
        )
        if f.unit == term.unit
    ]
    if not facts or any(
        f.status in ("unknown", "disputed") or f.value is None or not f.citations
        for f in facts
    ):
        return Truth.UNKNOWN
    if designation := term.mapped_designation:
        if any(
            f.status != "observed" or type(f.value) is not bool or not any(
                not cite.visual
                and _supports_mapped_designation(cite.quote, designation, f.value)
                and (document_id := cite.source_id.rsplit(":", 1)[0]) in case.source_manifest
                and case.source_manifest[document_id] == f.source_versions.get(document_id)
                and case.source_manifest[document_id] == case.verified_designation_sources.get(cite.source_id)
                for cite in f.citations
            )
            for f in facts
        ):
            return Truth.UNKNOWN
    if (
        len(
            {
                (type(f.value).__name__, json.dumps(f.value, sort_keys=True))
                for f in facts
            }
        )
        != 1
    ):
        return Truth.UNKNOWN
    value = facts[0].value
    if term.operator == "equals":
        if type(value) is not type(term.expected):
            return Truth.UNKNOWN
        answer = value == term.expected
    elif term.operator == "contains_any":
        if (
            not value
            or not term.expected
            or not isinstance(value, list)
            or not isinstance(term.expected, list)
            or not all(isinstance(x, str) for x in value + term.expected)
        ):
            return Truth.UNKNOWN
        # A partial list can prove presence, but cannot prove absence. Only the
        # explicitly sourced complete-proposal basis authorizes a negative gate.
        answer = bool(set(value) & set(term.expected))
        if not answer and (
            term.basis != "complete_proposal_scope"
            or not case.source_manifest
            or any(
                f.source_versions != case.source_manifest
                or not any(x.startswith("source-review:") for x in f.extraction_lineage)
                for f in facts
            )
            or set(value) - REVIEWED_ACTIVITY_TERMS
        ):
            return Truth.UNKNOWN
    else:
        if type(value) not in (int, float) or type(term.expected) not in (int, float):
            return Truth.UNKNOWN
        answer = value >= term.expected  # type: ignore[operator]
    return Truth.TRUE if answer else Truth.FALSE


def scope_review(policy: "PolicyRecord", case: "CaseKnowledge") -> dict[str, Any]:
    """Return a proof-bearing disposition without deciding whether tests are satisfied."""
    rule = policy.applicability
    if not rule:
        return {"truth": "unknown", "mode": "assess", "predicates": {}, "citations": []}
    if rule.source_sha != policy.source_sha or rule.review_hash != rule.fingerprint():
        raise ValueError("Applicability review is stale or was edited")
    values = {
        key: evaluate_predicate(term, case) for key, term in rule.predicates.items()
    }
    truth = evaluate_logic(rule.condition, values) if rule.condition else Truth.TRUE
    return {
        "truth": truth.value,
        "mode": rule.mode,
        "review_note": rule.review_note,
        "mapped_designations": {
            designation: values[key].value
            for key, term in rule.predicates.items()
            if (designation := term.mapped_designation)
        },
        "predicates": {
            key: {
                "truth": value.value,
                "fact_key": rule.predicates[key].fact_key,
                "fact_ids": [
                    f.fact_id
                    for f in case.matching(
                        rule.predicates[key].fact_key,
                        subject=rule.predicates[key].subject,
                        scenario=rule.predicates[key].scenario,
                        basis=rule.predicates[key].basis,
                    )
                    if f.unit == rule.predicates[key].unit
                ],
            }
            for key, value in values.items()
        },
        "citations": [c.model_dump() for c in rule.citations],
    }


def attach_reviews(
    root: Path, store: Store, records: list["PolicyRecord"]
) -> dict[str, Any]:
    """Attach manually source-reviewed configuration only when its exact sources match."""
    path = root / "config/applicability_bank.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get("version") != "source-applicability-v1":
        raise ValueError("Unknown applicability registry version")
    for entry in data["reviews"]:
        matching = [
            p
            for p in records
            if p.source_sha == entry["source_sha"]
            and (entry.get("reference") is None or p.reference == entry["reference"])
        ]
        if not matching:
            continue  # A changed source stays pending; never inherit old scope.
        rule = ApplicabilityRule.model_validate(
            {k: v for k, v in entry.items() if k != "reference"}
        )
        for cite in rule.citations + (
            rule.condition.anchors() if rule.condition else []
        ):
            page = store.read_pages([cite.source_id], case_id="")[0]
            if (
                page["sha"] != rule.source_sha
                or page["kind"] != "policy"
                or store.check_citation(
                    cite, "", data.get("reviewed_visual_sources", [])
                )
                not in ("valid", "visual_checked")
            ):
                raise ValueError(
                    "Applicability proof does not match the original policy"
                )
        rule.review_hash = rule.fingerprint()
        for policy in matching:
            if policy.applicability is not None:
                raise ValueError(
                    "Duplicate applicability review for one canonical record"
                )
            policy.applicability = rule.model_copy(deep=True)
    return {"sha": digest(path.read_text()), "facts": data["facts"]}


def reviewed_selection(
    case: "CaseKnowledge", bank: "PolicyKnowledge"
) -> tuple[dict[str, str], dict[str, Any]]:
    """Only current source-reviewed necessary gates may exclude automatically."""
    fixed, proofs = {}, {}
    for policy in bank.records:
        proof = scope_review(policy, case)
        proofs[policy.key] = proof
        if policy.role in ("reference", "framework") or proof["mode"] == "reference":
            fixed[policy.key] = "R"
        elif proof["truth"] == "false":
            fixed[policy.key] = "N"
    return fixed, proofs


def policy_review_candidates(
    case: "CaseKnowledge", bank: "PolicyKnowledge", fixed: dict[str, str],
    scope_proofs: dict[str, Any],
) -> dict[str, list[str]]:
    """Surface reviewed reminders and optional authored suggestions."""
    evidence: dict[str, list[CaseFact]] = {}
    for fact in case.active_facts():
        if fact.status not in {"unknown", "disputed"} and fact.value is not None and fact.value is not False and fact.citations:
            evidence.setdefault(fact.definition_key, []).append(fact)

    candidates = {}
    for policy in bank.records:
        if policy.key in fixed:
            continue
        rule = policy.applicability
        ids: list[str] = []
        if rule:
            ids.extend(
                fact.fact_id
                for key in rule.review_facts
                for fact in evidence.get(key, [])
                if (filter_ := rule.review_fact_filters.get(key)) is None or filter_.matches(fact)
            )
            if rule.review_on_scope_match and scope_proofs[policy.key]["truth"] == Truth.TRUE:
                ids.extend(
                    fact_id
                    for predicate in scope_proofs[policy.key]["predicates"].values()
                    if predicate["truth"] != Truth.UNKNOWN
                    for fact_id in predicate["fact_ids"]
                )
        for hint in policy.draft_review_hints:
            # A draft cannot bypass a reviewed filter on the same fact type.
            if rule and hint.fact_key in rule.review_facts:
                continue
            ids.extend(
                fact.fact_id for fact in evidence.get(hint.fact_key, [])
                if (hint.scenario is None or hint.scenario == fact.scenario)
                and (
                    hint.expected is None
                    or (type(hint.expected) is type(fact.value) and hint.expected == fact.value)
                    or (isinstance(fact.value, list) and hint.expected in fact.value)
                )
            )
        if ids:
            candidates[policy.key] = list(dict.fromkeys(ids))
    return candidates
