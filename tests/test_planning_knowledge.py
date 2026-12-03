"""Retained evidence-scope, conflict, version and uncertainty regressions."""

import importlib
import json

from planning.models import Citation
from planning.store import Store


def knowledge():
    """A missing knowledge owner is a feature failure rather than a collection error."""
    assert importlib.util.find_spec("planning.knowledge"), (
        "Missing two-sided knowledge module"
    )
    return importlib.import_module("planning.knowledge")


def case_store(tmp_path):
    """Supply two revisions as distinct original documents."""
    s = Store(tmp_path / "db")
    s.put_document("c", "case", "case-001", "case.pdf", "v1", 1)
    s.put_page("c", 1, "Six bedrooms. Gross area 150 m2. Meeting room 50 m2.")
    s.put_document("d", "case", "case-001", "revision.pdf", "v2", 1)
    s.put_page("d", 1, "Revision B: seven bedrooms.")
    return s


def fact(k, key="bedroom_count", value=6, **kwargs):
    """Build source-backed observations without inferring equivalence of quantities."""
    return k.CaseFact(
        definition_key=key,
        subject="building",
        scenario="proposed",
        value=value,
        status="observed",
        citations=[Citation(source_id="c:p1", quote="Six bedrooms.")],
        source_versions={"c": "v1"},
        **kwargs,
    )


def test_shared_fact_identity_preserves_measurement_basis_and_scope(tmp_path):
    """A shared field name must not collapse different quantities."""
    k = knowledge()
    facts = [
        fact(k),
        fact(k, "occupant_count"),
        fact(k, "floor_area", 150, unit="m2", basis="gross"),
        fact(k, "floor_area", 50, unit="m2", basis="meeting_room"),
    ]
    assert len({f.identity() for f in facts}) == 4
    assert len({f.fact_id for f in facts}) == 4


def test_conflicts_are_preserved_without_filename_precedence(tmp_path):
    """A later-looking document name is not proof of supersession."""
    k = knowledge()
    first = fact(k)
    other = k.CaseFact(
        definition_key="bedroom_count",
        subject="building",
        scenario="proposed",
        value=7,
        status="reported",
        citations=[Citation(source_id="d:p1", quote="seven bedrooms")],
        source_versions={"d": "v2"},
    )
    c = k.CaseKnowledge(case_id="case-001", documents=[], facts=[first, other])
    assert len(c.matching("bedroom_count")) == 2
    assert c.truth("bedroom_count", expected=6) == "unknown"
    assert c.conflicts()


def test_invalid_case_evidence_stays_unknown(tmp_path):
    """A valid source ID is not enough when its quotation is fabricated."""
    k = knowledge()
    s = case_store(tmp_path)
    f = fact(k)
    f.citations[0].quote = "Five bedrooms"
    validated, issues = k.validate_facts(s, "case-001", [f], set())
    assert issues and validated[0].status == "unknown"


def test_mapped_scope_requires_current_evidence_about_the_exact_designation(tmp_path):
    """A different designation and uncertain evidence cannot rule out mapped scope."""
    from planning.applicability import ScopePredicate, evaluate_predicate

    k = knowledge()
    term = ScopePredicate(
        fact_key="site.residential_policy_area", subject="site",
        scenario="unspecified", basis="adopted_policies_map", operator="equals", expected=True,
    )
    observation = k.CaseFact(
        definition_key=term.fact_key, subject=term.subject, scenario=term.scenario,
        value=False, basis=term.basis, status="observed", source_versions={"c": "v1"},
        citations=[Citation(source_id="c:p1", quote="The site is within the Primary Shopping Area.")],
    )
    store = Store(tmp_path / "index.sqlite3")
    store.put_document("c", "case", "case-001", "evidence.pdf", "v1", 1)
    case = k.case_knowledge(store, "case-001", root=tmp_path)
    case.facts.append(observation)
    assert evaluate_predicate(term, case) == "unknown"
    observation.citations[0].quote = "The application site is within the Residential Policy Area."
    assert evaluate_predicate(term, case) == "unknown"

    observation.citations[0].quote = "The application site is outside the Residential Policy Area on the adopted Policies Map."
    observation.status = "reported"
    assert evaluate_predicate(term, case) == "unknown"
    observation.status = "observed"
    # Claiming to have read the map does not turn the applicant's statement into map evidence.
    assert evaluate_predicate(term, case) == "unknown"
    registry = tmp_path / "config/supplemental_sources.json"
    registry.parent.mkdir()
    registry.write_text(json.dumps({"case_designation_sources": [
        {"case_id": "case-001", "source_id": "c:p1", "sha256": "v1"},
    ]}))
    case = k.case_knowledge(store, "case-001", root=tmp_path)
    case.facts.append(observation)
    assert evaluate_predicate(term, case) == "false"
    case.source_manifest["c"] = "v2"
    assert evaluate_predicate(term, case) == "unknown"
