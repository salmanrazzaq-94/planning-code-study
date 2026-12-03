"""Versioned scoped case evidence and canonical original policy knowledge."""

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from planning.applicability import ApplicabilityRule, attach_reviews
from planning.logic import Truth
from planning.models import Citation, Record
from planning.store import Store, digest, normalise


class PolicyRoutingHint(Record):
    text: str
    source_id: str
    quote: str


class PolicyReviewHint(Record):
    fact_key: str
    source_id: str
    quote: str
    expected: str | Literal[True] | None = None
    scenario: Literal["existing", "proposed", "historical", "unspecified"] | None = None


class PolicyRecord(Record):
    key: str
    policy_id: str
    document_id: str
    source_sha: str
    reference: str
    title: str
    role: str
    brief: str
    clauses: list[Citation]
    source_ids: list[str]
    routing_hint: PolicyRoutingHint | None = None
    draft_review_hints: list[PolicyReviewHint] = Field(
        default_factory=list, exclude_if=lambda hints: not hints
    )
    applicability: ApplicabilityRule | None = None
    evidence_requirements: dict[str, dict[str, Any]] = Field(default_factory=dict)


class PolicyKnowledge(Record):
    version: str = "planning-policies-v1"
    source_manifest: dict[str, str]
    records: list[PolicyRecord]
    fact_definitions: dict[str, "FactDefinition"]
    source_sections: dict[str, dict[str, Any]] = Field(default_factory=dict)
    prepared_from: dict[str, str] = Field(default_factory=dict)
    lineage: dict[str, Any] = Field(default_factory=dict)

    def snapshot(self) -> str:
        """Invalidate routing and assessment when any source or reviewed rule changes."""
        return fingerprint(self)

    def inventory(self, *, compact: bool = False) -> list[dict[str, str]]:
        """Every policy is represented; summaries only navigate to original clauses."""
        rows = []
        for record in self.records:
            row = {
                "key": record.key, "reference": record.reference,
                "title": record.title, "role": record.role,
            }
            if not compact:
                row["brief"] = record.brief
            if record.routing_hint:
                row["routing_hint"] = record.routing_hint.text
            rows.append(row)
        return rows


def fingerprint(value: Any) -> str:
    """Hash semantic content, not paths, timestamps or transient model aliases."""
    return digest(
        json.dumps(
            value.model_dump(mode="json") if isinstance(value, Record) else value,
            sort_keys=True,
        )
    )


class FactDefinition(Record):
    key: str
    value_type: Literal["text", "integer", "number", "boolean", "list[text]"] = "text"
    scope: str = "proposal"
    purpose: str = ""
    unit: str = ""
    unit_aliases: list[str] = Field(default_factory=list, exclude_if=lambda aliases: not aliases)

    def observation_error(self, value: object, unit: str, status: str) -> str | None:
        """Validate the shape of an observation without inferring its truth."""
        if value is None and status in {"unknown", "disputed"}:
            return None
        match self.value_type:
            case "text":
                valid = isinstance(value, str) and bool(value.strip())
            case "integer":
                valid = isinstance(value, int) and not isinstance(value, bool) and value >= 0
            case "number":
                valid = type(value) is int or (isinstance(value, float) and math.isfinite(value))
            case "boolean":
                valid = isinstance(value, bool)
            case "list[text]":
                valid = isinstance(value, list) and bool(value) and all(
                    isinstance(item, str) and item.strip() for item in value
                )
        if not valid:
            return f"{self.key} requires a {self.value_type} value"
        allowed = [self.unit, *self.unit_aliases]
        if unit.strip().casefold() not in {label.casefold() for label in allowed}:
            return f"{self.key} requires unit {self.unit or '(blank)'}; got {unit!r}"
        return None


PolicyKnowledge.model_rebuild()


class CaseFact(Record):
    definition_key: str
    subject: str
    scenario: Literal["existing", "proposed", "historical", "unspecified"]
    value: str | int | float | bool | list[str] | None
    unit: str = ""
    basis: str = "unspecified"
    status: Literal["reported", "observed", "derived", "disputed", "unknown"]
    citations: list[Citation]
    source_versions: dict[str, str] = Field(default_factory=dict)
    explanation: str = ""
    derived_from: list[str] = Field(default_factory=list)
    supersedes: list[str] = Field(default_factory=list)
    extraction_lineage: list[str] = Field(default_factory=list)

    def identity(self) -> tuple[str, ...]:
        """A room, building, measurement basis and scenario are distinct subjects."""
        return self.definition_key, self.subject, self.scenario, self.unit, self.basis

    @property
    def fact_id(self) -> str:
        """Stable evidence identity changes when value, source or qualification changes."""
        return "fact-" + fingerprint(self)[:20]


class DocumentDistillation(Record):
    document_id: str
    source_sha: str
    summary: str
    facts: list[CaseFact]
    citations: list[Citation]
    visual_sources: list[str] = Field(default_factory=list)
    lineage: str


class CaseKnowledge(Record):
    case_id: str
    documents: list[DocumentDistillation]
    facts: list[CaseFact]
    source_manifest: dict[str, str] = Field(default_factory=dict)
    verified_designation_sources: dict[str, str] = Field(default_factory=dict, exclude_if=lambda sources: not sources)
    missing_documents: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)

    def active_facts(self) -> list[CaseFact]:
        """Project current observations while retaining superseded versions in the ledger."""
        retired = {old for fact in self.facts for old in fact.supersedes}
        return [f for f in self.facts if f.fact_id not in retired]

    def matching(
        self,
        key: str,
        *,
        subject: str | None = None,
        scenario: str | None = None,
        basis: str | None = None,
    ) -> list[CaseFact]:
        """Return alternatives; do not silently choose the most convenient source."""
        retired = {old for fact in self.facts for old in fact.supersedes}
        return [
            f
            for f in self.facts
            if f.definition_key == key
            and f.fact_id not in retired
            and (subject is None or f.subject == subject)
            and (scenario is None or f.scenario == scenario)
            and (basis is None or f.basis == basis)
        ]

    def truth(
        self,
        key: str,
        *,
        expected: Any = True,
        subject: str | None = None,
        scenario: str | None = None,
    ) -> str:
        """Contradictions, absence and unknown evidence cannot establish an exclusion."""
        facts = self.matching(key, subject=subject, scenario=scenario)
        if not facts or any(
            f.status in ("unknown", "disputed") or not f.citations or f.value is None
            for f in facts
        ):
            return Truth.UNKNOWN
        if len({f.identity() for f in facts}) != 1:
            return Truth.UNKNOWN
        values = {
            (type(f.value).__name__, json.dumps(f.value, sort_keys=True)) for f in facts
        }
        if len(values) != 1:
            return Truth.UNKNOWN
        if type(facts[0].value) is not type(expected):
            return Truth.UNKNOWN
        return (
            Truth.TRUE
            if type(facts[0].value) is type(expected) and facts[0].value == expected
            else Truth.FALSE
        )

    def conflicts(self) -> list[str]:
        """Keep contradictory active observations visible without filename precedence."""
        groups: dict[tuple[str, ...], list[CaseFact]] = defaultdict(list)
        retired = {old for f in self.facts for old in f.supersedes}
        for fact in self.facts:
            if fact.fact_id not in retired:
                groups[fact.identity()].append(fact)
        return [
            "Conflicting observations: " + "/".join(key)
            for key, group in groups.items()
            if len({json.dumps(f.value, sort_keys=True) for f in group}) > 1
        ]

    def snapshot(self) -> str:
        """Bind dependent assessments to both source versions and evidence content."""
        return fingerprint(self.model_dump(exclude={"issues"}))


def validate_facts(
    store: Store, case_id: str, facts: list[CaseFact], visuals: set[str]
) -> tuple[list[CaseFact], list[str]]:
    """Preserve invalid claims for inspection but prevent their use as established facts."""
    issues = []
    docs = {
        d["id"]: d
        for d in store.documents(case_id=case_id)
        if d["kind"] in ("case", "fixture")
    }
    for fact in facts:
        valid = []
        for cite in fact.citations:
            try:
                page = store.read_pages([cite.source_id], case_id=case_id)[0]
            except ValueError:
                continue
            doc = docs.get(page["document_id"])
            if (
                doc
                and fact.source_versions.get(doc["id"]) == doc["sha"]
                and store.check_citation(cite, case_id, visuals)
                in ("valid", "visual_checked")
            ):
                valid.append(cite)
        if len(valid) != len(fact.citations) or not valid:
            issues.append(
                "Unverified case fact: " + fact.definition_key + " / " + fact.subject
            )
            fact.status = "unknown"
    return facts, issues


def case_knowledge(store: Store, case_id: str, *, root: Path | None = None) -> CaseKnowledge:
    """Start an investigation from the current original documents."""
    manifest = {
        doc["id"]: doc["sha"] for doc in store.documents(kind="case", case_id=case_id)
    }
    verified: dict[str, str] = {}
    if root is not None and (registry := root / "config/supplemental_sources.json").is_file():
        for source in json.loads(registry.read_text()).get("case_designation_sources", []):
            source_id, sha = source["source_id"], source["sha256"]
            if source["case_id"] == case_id and manifest.get(source_id.rsplit(":", 1)[0]) == sha:
                verified[source_id] = sha
    return CaseKnowledge(
        case_id=case_id,
        documents=[],
        facts=[],
        source_manifest=manifest,
        verified_designation_sources=verified,
        missing_documents=list(manifest),
    )


POLICY_SEED = "artifacts/policy_seed.json"
PREPARATION_INPUTS = (
    "config/fact_bank.json",
    "config/applicability_bank.json",
    "config/supplemental_sources.json",
    "config/assessment_bindings.json",
)


def _validate_policy_note(
    store: Store, policy: PolicyRecord, hint: PolicyRoutingHint | PolicyReviewHint
) -> None:
    text = Citation(source_id=hint.source_id, quote=hint.quote)
    quote = normalise(text.quote)
    if (
        not quote
        or text.source_id not in policy.source_ids
        or store.check_citation(text, "") != "valid"
        or not any(
            not clause.visual and clause.source_id == text.source_id and quote in normalise(clause.quote)
            for clause in policy.clauses
        )
    ):
        raise ValueError(f"{policy.key} policy note does not cite its own original policy excerpt")


def validate_policy_notes(
    store: Store, policy: PolicyRecord, fact_definitions: dict[str, FactDefinition]
) -> None:
    """Check that draft notes cite the right source and use known fact types."""
    if hint := policy.routing_hint:
        if not hint.text.strip() or len(hint.text) > 220 or len(hint.text.splitlines()) != 1:
            raise ValueError("Policy routing hint must be one line of up to 220 characters")
        _validate_policy_note(store, policy, hint)
    triggers = {(h.fact_key, h.expected, h.scenario) for h in policy.draft_review_hints}
    if (
        len(triggers) != len(policy.draft_review_hints)
        or {h.fact_key for h in policy.draft_review_hints} - fact_definitions.keys()
    ):
        raise ValueError(f"{policy.key} has an unknown or duplicate draft review fact")
    for review_hint in policy.draft_review_hints:
        _validate_policy_note(store, policy, review_hint)


def validate_policy_knowledge(root: Path, store: Store, bank: PolicyKnowledge) -> None:
    """No stale source, revoked scope review or changed definition reaches a provider."""
    current = {d["id"]: d["sha"] for d in store.documents(kind="policy")}
    if bank.source_manifest != current:
        raise ValueError(
            "Policy sources changed; offline source review/preparation is required. File deletion is not repeal."
        )
    for relative, sha in bank.prepared_from.items():
        path = root / relative
        if not path.exists() or digest(path.read_text()) != sha:
            raise ValueError(
                "Knowledge input changed; run offline prepare-knowledge: " + relative
            )
    for policy in bank.records:
        if current.get(policy.document_id) != policy.source_sha:
            raise ValueError("Stale policy record")
        if (
            policy.applicability
            and policy.applicability.review_hash != policy.applicability.fingerprint()
        ):
            raise ValueError("Edited applicability review")
        if policy.applicability and set(policy.applicability.review_facts) - bank.fact_definitions.keys():
            raise ValueError("Unknown fact in source-reviewed policy candidate criteria")
        if any(
            store.check_citation(
                c, "", {x.source_id for x in policy.clauses if x.visual}
            )
            not in ("valid", "visual_checked")
            for c in policy.clauses
        ):
            raise ValueError("Policy clause does not match its original source")
        validate_policy_notes(store, policy, bank.fact_definitions)
        for requirement in policy.evidence_requirements.values():
            if set(requirement["fact_keys"]) - bank.fact_definitions.keys():
                raise ValueError(
                    "Unknown shared fact in source-backed evidence binding"
                )
            for raw in requirement["citations"]:
                cite = Citation.model_validate(raw)
                if (
                    cite.visual
                    or cite.source_id not in policy.source_ids
                    or store.check_citation(cite, "") != "valid"
                ):
                    raise ValueError(
                        "Evidence obligation does not match its governing original"
                    )


def assemble_policy_knowledge(
    root: Path, store: Store, *, rebuilt: PolicyKnowledge | None = None
) -> PolicyKnowledge:
    """Load the seed or reconstructed inventory and attach reviewed configuration."""
    original = rebuilt if rebuilt is not None else PolicyKnowledge.model_validate_json(
        (root / POLICY_SEED).read_text()
    )
    records = original.records
    by_key = {p.key: p for p in records}
    if len(by_key) != len(records):
        raise ValueError("Duplicate canonical policy identity")
    definitions = dict(original.fact_definitions)
    config = json.loads((root / "config/fact_bank.json").read_text())
    for value in config["definitions"]:
        definitions[value["key"]] = FactDefinition(
            key=value["key"],
            value_type=value["type"],
            scope=value.get("scope", "proposal"),
            purpose=value.get("purpose", ""),
            unit=value.get("unit", ""),
            unit_aliases=value.get("unit_aliases", []),
        )
    registry = attach_reviews(root, store, records)
    for value in registry.get("facts", []):
        definitions[value["key"]] = FactDefinition.model_validate(value)
    if rebuilt is not None:
        # Retain whole NPPF chapters. Their reminder citations anchor individual
        # paragraphs and do not replace the chapter's original source window.
        for record in records:
            if record.applicability and not record.reference.startswith("NPPF chapter "):
                record.clauses = record.applicability.citations
    bindings = json.loads((root / "config/assessment_bindings.json").read_text())
    for entry in bindings["policies"]:
        policy = by_key[entry["policy_key"]]
        if policy.source_sha != entry["source_sha"]:
            raise ValueError("Source-backed evidence obligations need fresh source review")
        policy.evidence_requirements = entry["requirements"]
    paths = PREPARATION_INPUTS if rebuilt is not None else (POLICY_SEED, *PREPARATION_INPUTS)
    original.prepared_from = {p: digest((root / p).read_text()) for p in paths}
    original.fact_definitions = definitions
    validate_policy_knowledge(root, store, original)
    return original


def save_policy_knowledge(store: Store, result: PolicyKnowledge) -> None:
    """Install only a fully prepared catalogue, retaining any replaced version."""
    target = store.path.parent / "policy_knowledge.json"
    content = result.model_dump_json(indent=2) + "\n"
    previous = target.read_text() if target.exists() else None
    if previous == content:
        return
    if previous is not None:
        history = target.parent / "policy_history"
        history.mkdir(exist_ok=True)
        (history / (digest(previous)[:16] + ".json")).write_text(previous)
    pending = target.with_suffix(".tmp")
    pending.write_text(content)
    pending.replace(target)


def read_knowledge(root: Path, store: Store) -> PolicyKnowledge:
    """Read the generated bank for this runtime and verify its original sources."""
    path = store.path.parent / "policy_knowledge.json"
    if not path.is_file():
        raise ValueError("Run planning prepare-knowledge with the same --runtime first")
    bank = PolicyKnowledge.model_validate_json(path.read_text())
    validate_policy_knowledge(root, store, bank)
    return bank
