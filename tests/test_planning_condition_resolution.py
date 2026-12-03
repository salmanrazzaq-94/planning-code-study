"""Tree advice can support a condition only when the submitted layout gives it a basis."""

from pathlib import Path

import pymupdf
import pytest
from planning_fixtures import setup

from planning.investigation import SourceInvestigationTools
from planning.knowledge import case_knowledge
from planning.models import Citation
from planning.officer import DraftRepository, Proposal


def tree_proposal(tmp_path, *, layout_known):
    """Use the original advice and policy with two explicitly synthetic layouts."""
    store, bank = setup(tmp_path, case_id="fixture-tree")
    root = Path(__file__).resolve().parents[1]
    with pymupdf.open(root / "data/doncaster/applications/case-002/consultation_reply_tree_officer.pdf") as original:
        store.put_document("advice", "case", "fixture-tree", "tree_officer.pdf", "advice-v1", 1)
        store.put_page("advice", 1, original[0].get_text(sort=True))
    with pymupdf.open(root / "data/local_policy/Doncaster_Local_Plan_Adopted_23_Sept_2021.pdf") as original:
        text = original[121].get_text(sort=True)
    clause = text[text.index("Policy 32: Woodlands, Trees and Hedgerows"):].strip()
    store.put_page("p", 1, text)
    policy = bank.records[0]
    policy.key, policy.reference, policy.title = "L32", "Policy 32", "Trees"
    policy.clauses = [Citation(source_id="p:p1", quote=clause)]
    if layout_known:
        layout = "Synthetic coordinated plan: the drive, foundation and drainage are outside the surveyed root protection area. The marked fence and materials storage locations leave a separate construction access."
    else:
        layout = "Synthetic sketch: the drive crosses the root protection area near the trunk. The proposed access is the only way to reach the building site. No method or alternative route is shown."
    store.put_page("c", 1, layout)
    sources = SourceInvestigationTools(store, case_knowledge(store, "fixture-tree"), bank, "fixture")
    sources.inspect(["L32"], ["c:p1", "advice:p1"], [])
    layout_handle = next(h for h, c in sources.anchors.items() if c.source_id == "c:p1")
    policy_handle = next(h for h, c in sources.anchors.items() if c.source_id == "p:p1")
    citations = [
        {"source_id": handle, "quote": "", "visual": False}
        for handle, cite in sources.anchors.items()
        if cite.source_id in {"p:p1", "c:p1"} or "preferably not be left as a condition" in " ".join(cite.quote.split())
    ]
    issue = {
        "question": "Can the construction access and works protect the retained oak?",
        "policy_keys": ["L32"],
        "fact_ids": [],
        "evidence_status": "supported" if layout_known else "missing",
        "resolution": "conditionable" if layout_known else "unresolved_material",
        "analysis": layout,
        "condition_option": "Approve and install the protection fence before bringing equipment on site.",
        "condition_judgment": (
            "The secured route and fence line can coexist on the submitted layout. The condition reserves installation and maintenance details."
            if layout_known else
            "The sole construction access would cross the fenced area. Fencing alone would block access. The scheme needs a workable access method before determination."
        ),
        "condition_sources": [layout_handle] if layout_known else [],
        "reason": "Retain the oak under a protection condition." if layout_known else "The proposed construction access does not demonstrate feasible oak protection under Policy 32.",
        "conditions": ["Before bringing equipment on site, install approved fencing and keep it in place until construction is complete."] if layout_known else [],
        "citations": citations,
        "source_check": "Compared the submitted access and protection geometry, operative tree policy and consultee's qualified advice.",
    }
    value = {
        "decision": "approve" if layout_known else "refuse",
        "summary": "Tree protection assessment",
        "issues": [issue],
        "unresolved_issues": [] if layout_known else ["A workable construction route or arboricultural method assessment is required."],
        "hmo_checks": [],
    }
    return DraftRepository(store, bank, sources, tmp_path / "runs/fixture"), value, policy_handle


def test_condition_requires_a_case_source_and_is_preserved_in_the_draft(tmp_path):
    """An actual layout can justify a specific condition, a policy citation alone cannot."""
    writer, value, policy_handle = tree_proposal(tmp_path, layout_known=True)
    issue = value["issues"][0]
    actual_sources = issue["condition_sources"]
    for invalid in ([], [policy_handle], ["T9999"]):
        issue["condition_sources"] = invalid
        with pytest.raises(ValueError, match="condition.*case evidence"):
            writer.write(Proposal.model_validate(value))
    issue["condition_sources"] = actual_sources
    saved = writer.load(writer.write(Proposal.model_validate(value))["candidate_id"])["candidate"]
    assert saved["decision"]["conditions"] == issue["conditions"]
    assert saved["issues"][0]["condition_evidence"][0]["source_id"] == "c:p1"
    assert "separate construction access" in saved["issues"][0]["condition_evidence"][0]["quote"]


def test_material_layout_conflict_cannot_be_deferred_in_an_approval(tmp_path):
    """The approval export cannot carry a material issue that still blocks acceptability."""
    writer, value, _ = tree_proposal(tmp_path, layout_known=False)
    value["decision"] = "approve"
    with pytest.raises(ValueError, match="Approval cannot contain an unresolved refusal ground"):
        writer.write(Proposal.model_validate(value))
    value["decision"] = "refuse"
    saved = writer.load(writer.write(Proposal.model_validate(value))["candidate_id"])["candidate"]
    assert saved["issues"][0]["evidence_status"] == "missing"
    assert saved["issues"][0]["refusal_ground"]
    assert saved["decision"]["reasons"] == [value["issues"][0]["reason"]]
    assert not saved["decision"]["conditions"]
