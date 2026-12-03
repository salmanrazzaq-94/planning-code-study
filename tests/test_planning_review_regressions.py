"""One fix pass for the independent review's substantive findings."""

import json
from pathlib import Path

import pytest

from planning.knowledge import CaseFact, CaseKnowledge, FactDefinition, PolicyRecord
from planning.models import Citation


@pytest.mark.parametrize(("policy_key", "fact_key", "scenario", "value", "remind"), [
    ("L34", "heritage_context", "existing", "The site is outside a conservation area.", False),
    ("L34", "heritage_context", "existing", "The site is outside the Old Town Conservation Area.", False),
    ("L35", "heritage_context", "existing", "No conservation area or listed building is identified.", False),
    ("L35", "heritage_context", "existing", "The originals do not identify an affected heritage asset.", False),
    ("N16", "heritage_context", "existing", "The site is outside a conservation area but affects the setting of a listed building.", True),
    ("N16", "heritage_context", "existing", "The site is outside the town centre and within the Old Town Conservation Area.", True),
    ("N16", "heritage_context", "existing", "No heritage assessment was submitted for the listed building.", True),
    ("L34", "heritage_context", "existing", "Not listed, but historic fabric contributes to the street.", True),
    ("L32", "ecology_trees", "existing", "No trees or likely biodiversity effects were identified.", False),
    ("L26", "ecology_trees", "existing", "No trees or likely biodiversity effects were identified.", False),
    ("L29", "ecology_trees", "existing", "Mature trees and a hedgerow along the boundary are to be retained.", True),
    ("L30", "ecology_trees", "existing", "No trees are affected, but a bat roost is present in the loft.", True),
    ("L17", "access_parking", "proposed", "Four car parking spaces in the garage.", False),
    ("L17", "access_parking", "proposed", "The new footway joins the village centre.", True),
    ("L16", "waste_cycle_storage", "proposed", "There is a bin store with kerbside collection.", False),
    ("L16", "waste_cycle_storage", "proposed", "The drawing does not show any secure bicycle parking.", True),
    ("L51", "community_economic_context", "proposed", "Additional workspace will support the local economy.", False),
    ("L51", "community_economic_context", "proposed", "The scheme removes a local meeting hall.", True),
    ("L51", "community_economic_context", "proposed", "The retained premises are used for local meetings and outreach.", True),
    ("L41", "proposed_works", "proposed", "The chimney and elevations are retained.", True),
    ("L41", "proposed_use", "proposed", "One new-build bungalow with an attached garage.", True),
    ("L41", "proposed_use", "proposed", "A meeting room in the existing building.", False),
    ("L55", "contamination_history", "existing", "No known or suspected contamination is reported.", False),
    ("L55", "contamination_history", "existing", "No investigation is provided for the former petrol filling station.", True),
    ("L07", "unit_count", "existing", 20, False),
    ("L07", "unit_count", "proposed", 0, False),
    ("L07", "unit_count", "proposed", 20, True),
])
def test_reminders_require_relevant_evidence_in_the_shared_fact(policy_key, fact_key, scenario, value, remind):
    """Exercise the shipped rule against ordinary and mixed planning observations."""
    from planning.applicability import (
        ApplicabilityRule,
        policy_review_candidates,
        reviewed_selection,
    )
    from planning.knowledge import PolicyKnowledge

    root = Path(__file__).resolve().parents[1]
    seed = json.loads((root / "artifacts/policy_seed.json").read_text())
    record = PolicyRecord.model_validate(next(p for p in seed["records"] if p["key"] == policy_key))
    rules = json.loads((root / "config/applicability_bank.json").read_text())["reviews"]
    raw = next(p for p in rules if p.get("reference") == record.reference)
    rule = ApplicabilityRule.model_validate({k: v for k, v in raw.items() if k != "reference"})
    rule.review_hash = rule.fingerprint()
    record.applicability = rule
    bank = PolicyKnowledge(source_manifest={}, records=[record], fact_definitions={})
    fact = CaseFact(definition_key=fact_key, subject="application site", scenario=scenario,
                    value=value, status="observed",
                    citations=[Citation(source_id="c:p1", quote=str(value))])
    case = CaseKnowledge(case_id="test-application", documents=[], facts=[fact])
    fixed, proofs = reviewed_selection(case, bank)
    assert policy_review_candidates(case, bank, fixed, proofs) == ({policy_key: [fact.fact_id]} if remind else {})
    assert policy_key not in fixed


def test_hmo_private_room_and_bedroom_facts_do_not_satisfy_whole_property_tests(
    tmp_path,
):
    """Policy9(A)/(C) bind shared facilities and whole living space to intended persons."""
    from planning import officer

    assert hasattr(officer, "hmo_evidence_obligations"), (
        "Missing enforced source-backed HMO evidence bindings"
    )
    root = Path(__file__).resolve().parents[1]
    seed = json.loads((root / "artifacts/policy_seed.json").read_text())
    raw = next(p for p in seed["records"] if p["key"] == "L09")
    raw["evidence_requirements"] = json.loads(
        (root / "config/assessment_bindings.json").read_text()
    )["policies"][0]["requirements"]
    from planning.knowledge import PolicyKnowledge

    bank = PolicyKnowledge(
        source_manifest={},
        records=[PolicyRecord.model_validate(raw)],
        fact_definitions={
            "occupant_count": FactDefinition(key="occupant_count", value_type="integer"),
            "communal_facilities": FactDefinition(key="communal_facilities"),
            "whole_property_accommodation": FactDefinition(key="whole_property_accommodation"),
        },
    )
    facts = [
        CaseFact(
            definition_key=key,
            subject=subject,
            scenario="proposed",
            value=value,
            basis=basis,
            status="reported",
            citations=[Citation(source_id="c:p1", quote="Six bedrooms.")],
        )
        for key, subject, value, basis in [
            ("bedroom_count", "whole HMO", 9, "bedrooms"),
            ("floor_area", "private kitchen", 4.6, "private room"),
            ("floor_area", "living area", 15.7, "one room"),
            ("proposed_use", "whole HMO", "HMO expansion", "application"),
        ]
    ]
    case = CaseKnowledge(
        case_id="case-001", documents=[], facts=facts, source_manifest={"c": "case-v1"}
    )
    obligations = officer.hmo_evidence_obligations(
        case, bank, {"L01": "A", "L09": "A"}
    )
    assert set(obligations) == {"L09/A", "L09/C"}
    assert {
        d for o in obligations.values() for d, v in o["facts"].items() if v["unknown"]
    } >= {"occupant_count", "communal_facilities", "whole_property_accommodation"}
    for obligation in obligations.values():
        assert obligation["source_citations"]
        assert all(not v["fact_keys"] for v in obligation["facts"].values())

    # A saved case ledger can contain records from before intake checked fact types.
    old_facts = [
        CaseFact(
            definition_key=key, subject="whole HMO", scenario="proposed",
            value=value, unit=unit, status="observed", citations=facts[0].citations,
        )
        for key, value, unit in [
            ("occupant_count", "banana", "m2"),
            ("communal_facilities", True, ""),
            ("whole_property_accommodation", -2, ""),
        ]
    ]
    legacy = case.model_copy(update={"facts": facts + old_facts})
    obligations = officer.hmo_evidence_obligations(legacy, bank, {"L09": "A"})
    assert all(value["unknown"] for o in obligations.values() for value in o["facts"].values())


def test_hmo_unknown_cannot_be_reported_established_or_deferred_without_feasibility(
    tmp_path,
):
    """Unknown means review, not automatic refusal or fabricated compliance."""
    from planning import officer

    assert hasattr(officer, "hmo_review_blockers"), "Missing HMO evidence export guard"
    obligations = {
        "L09/A": {"facts": {"occupant_count": {"unknown": True, "fact_keys": []}}}
    }
    check = {
        "supported": True,
        "conditionability_sound": True,
        "explanation": "Bedrooms prove capacity",
        "resolution": "established",
    }
    assert officer.hmo_review_blockers(
        {"L09/A": check},
        obligations,
        {"decision": "approve", "conditions": [{"text": "Agree details later"}]},
    )
    check.update(resolution="conditioned", explanation="")
    assert officer.hmo_review_blockers(
        {"L09/A": check},
        obligations,
        {"decision": "approve", "conditions": [{"text": "Agree details later"}]},
    )
    check.update(
        resolution="not_decisive",
        explanation="Other supported grounds independently justify refusal; these unresolved matters must be reassessed before any approval.",
    )
    assert not officer.hmo_review_blockers(
        {"L09/A": check}, obligations, {"decision": "refuse", "conditions": []}
    )


def test_hmo_unknown_evidence_can_support_a_cited_refusal():
    """Missing whole-property information can be an evidence-based reason to refuse."""
    from planning.officer import hmo_review_blockers

    obligations = {
        "L09/A": {"facts": {"shared_facilities": {"unknown": True, "fact_keys": []}}},
        "L09/C": {"facts": {"occupant_count": {"unknown": True, "fact_keys": []}}},
    }
    checks = {
        key: {
            "supported": False,
            "conditionability_sound": False,
            "resolution": "unresolved",
            "explanation": "Submitted drawings do not establish the whole-property provision.",
        }
        for key in obligations
    }
    linked = {"decision": "refuse", "conditions": [], "refusal_policy_keys": {"L09"}}
    assert not hmo_review_blockers(checks, obligations, linked)
    assert hmo_review_blockers(checks, obligations, {**linked, "refusal_policy_keys": {"L13"}})
    assert hmo_review_blockers(checks, obligations, {**linked, "decision": "approve"})
    checks["L09/C"]["explanation"] = ""
    assert hmo_review_blockers(checks, obligations, linked)


def test_unrelated_condition_cannot_satisfy_hmo_requirements():
    """A separate condition allows no inference that HMO accommodation is secured."""
    from planning.officer import hmo_review_blockers

    obligations = {
        "L09/C": {"facts": {
            "whole_property_accommodation": {"unknown": False, "fact_keys": ["known-layout"]},
            "occupant_count": {"unknown": True, "fact_keys": []},
        }},
    }
    checks = {"L09/C": {
        "supported": True, "conditionability_sound": True, "resolution": "conditioned",
        "explanation": "An occupancy cap can secure an established workable layout.",
    }}
    draft = {"decision": "approve", "conditions": [{"text": "Protect retained trees."}]}
    assert hmo_review_blockers(checks, obligations, draft)
