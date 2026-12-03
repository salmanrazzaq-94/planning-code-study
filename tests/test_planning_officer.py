"""The single SDK investigation saves a source-checked revision through a tool."""

import importlib.util
import json

import pytest
from planning_fixtures import setup

from planning.knowledge import FactDefinition, case_knowledge


def prepared(tmp_path):
    """Inspect originals and record one current neutral observation."""
    from planning.investigation import SourceInvestigationTools

    store, bank = setup(tmp_path)
    bank.fact_definitions["access_parking"] = FactDefinition(key="access_parking", value_type="text", scope="building and revision")
    source = SourceInvestigationTools(store, case_knowledge(store, "case-001"), bank, "run_fixture")
    source.inspect(["L01"], ["c:p1"], [])
    case_handle = next(k for k, c in source.anchors.items() if c.source_id == "c:p1")
    fact = {"definition_key": "access_parking", "subject": "building", "scenario": "proposed", "value": "One parking space", "unit": "", "basis": "written application", "status": "reported", "citations": [{"source_id": case_handle, "quote": "", "visual": False}], "explanation": "Written original", "supersedes": []}
    source.dispatch("record_observations", {"facts": [fact]})
    return store, bank, source


def test_cold_start_ignores_previous_case_evidence_and_retains_accounting(tmp_path):
    """A fresh proof can use the same audit DB without feeding the prior ledger back."""
    store, bank, source = prepared(tmp_path)
    assert source.case.active_facts()
    original_manifest = dict(source.case.source_manifest)
    store.put_document("imported-geo", "fixture", "case-001", "fixture:old-lookup", "old", 1)
    store.put_page("imported-geo", 1, "Previous case-specific lookup")
    cold = case_knowledge(store, "case-001")
    assert cold.facts == [] and cold.documents == []
    assert cold.missing_documents == ["c"]
    assert original_manifest == cold.source_manifest
    from planning.investigation import SourceInvestigationTools
    reader = SourceInvestigationTools(store, cold, bank, "cold")
    result, _ = reader.dispatch("inspect_sources", {"policy_keys": [], "source_ids": ["imported-geo:p1"], "image_ids": []})
    assert "error" in result
    assert store.distillation("case-001", "c", "case-v1")


def proposal(source):
    """One issue owns its evidence, reasoning, officer paragraph and conditions."""
    citations = [{"source_id": k, "quote": "", "visual": False} for k in source.anchors]
    return {"decision": "approve", "summary": "The parking arrangement is acceptable", "issues": [{"question": "Is parking adequate?", "policy_keys": ["L01"], "fact_ids": [source.case.active_facts()[0].fact_id], "evidence_status": "supported", "analysis": "Written evidence shows one parking space; the condition retains it.", "condition_option": "Retain the parking space", "condition_judgment": "The demonstrated space can remain available under an enforceable condition.", "resolution": "conditionable", "condition_sources": [next(h for h, cite in source.anchors.items() if cite.source_id == "c:p1")], "reason": "One parking space is provided in accordance with the policy.", "conditions": ["Keep the provided parking space available."], "citations": citations, "source_check": "Opened and compared the original application and operative parking clause."}], "unresolved_issues": [], "hmo_checks": []}


def test_draft_tool_saves_versioned_candidate_without_assignment_export(tmp_path):
    """A candidate is written only inside this case/run; export is a later step."""
    assert importlib.util.find_spec("planning.officer"), "Missing SDK officer workflow"
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    folder = tmp_path / "runs/run_fixture"
    writer = DraftRepository(store, bank, source, folder)
    result = writer.write(Proposal.model_validate(proposal(source)))
    assert result["candidate_id"]
    saved = json.loads((folder / "candidates/candidate-001.json").read_text())
    assert saved["decision"]["decision"] == "approve"
    assert saved["needs_review"]
    assert not (folder / "decision.json").exists()
    assert writer.load(result["candidate_id"])["sha256"] == result["sha256"]
    assert writer.write(Proposal.model_validate(proposal(source)))["candidate_id"] != result["candidate_id"]


def test_unopened_or_wrong_modality_source_cannot_be_written(tmp_path):
    """Draft writing must not turn a fabricated handle into original evidence."""
    assert importlib.util.find_spec("planning.officer"), "Missing SDK officer workflow"
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    value = proposal(source)
    value["issues"][0]["citations"] = [{"source_id": "T999999", "quote": "", "visual": False}]
    with pytest.raises(ValueError, match="source|handle|citation"):
        writer.write(Proposal.model_validate(value))
    value = proposal(source)
    value["issues"][0]["citations"][0]["visual"] = True
    with pytest.raises(ValueError, match="source|modality|visual"):
        writer.write(Proposal.model_validate(value))
    assert not list((tmp_path / "runs").glob("*/candidates/*.json"))


def test_default_writer_retains_pending_designation_as_an_officer_check(tmp_path):
    """A cited policy with unresolved map scope is never treated as governing."""
    from planning.applicability import ApplicabilityRule, ScopePredicate
    from planning.knowledge import PolicyRecord
    from planning.logic import Logic
    from planning.models import Citation
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    key = "L77"
    quote = "Within the Waterfront Policy Area, development must retain public access."
    store.put_document("waterfront", "policy", None, "waterfront.pdf", "waterfront-v1", 1)
    store.put_page("waterfront", 1, quote)
    bank.source_manifest["waterfront"] = "waterfront-v1"
    cite = Citation(source_id="waterfront:p1", quote=quote)
    rule = ApplicabilityRule(
        source_sha="waterfront-v1", mode="assess", citations=[cite],
        review_note="The adopted map defines the area.",
        condition=Logic(op="atom", atom_id="mapped_area", children=[], citations=[]),
        predicates={"mapped_area": ScopePredicate(
            fact_key="site.waterfront_policy_area", subject="site", scenario="unspecified",
            basis="adopted_policies_map", operator="equals", expected=True,
        )},
    )
    rule.review_hash = rule.fingerprint()
    bank.records.append(PolicyRecord(
        key=key, policy_id="waterfront", document_id="waterfront", source_sha=rule.source_sha,
        reference="Policy 77", title="Waterfront Policy Area", role="policy", brief=quote,
        clauses=[cite], source_ids=[cite.source_id], applicability=rule,
    ))
    source.inspect([key], [], [])
    value = proposal(source)
    independent_issue = value["issues"][0]
    mixed_issue = dict(
        independent_issue, policy_keys=["L01", key],
        reason="The proposal conflicts with the parking policy and Policy 77.",
    )
    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    with pytest.raises(ValueError, match="separate.*L77|L77.*separate"):
        writer.write(Proposal.model_validate(dict(value, issues=[mixed_issue])))
    assert writer.last is None

    value["issues"].append(dict(
        independent_issue, question="Is the site in the waterfront area?", policy_keys=[key],
        resolution="unresolved_non_decisive", conditions=[], condition_sources=[],
        reason="Apply the waterfront requirements if the map confirms the designation.",
    ))
    saved = writer.load(writer.write(Proposal.model_validate(value))["candidate_id"])["candidate"]
    assert saved["policy_dispositions"][key] == "U"
    assert saved["policy_coverage"][key]["status"] == "check_scope"
    assert [i["policy_keys"] for i in saved["issues"]] == [["L01"]]
    assert saved["decision"]["reasons"] == [independent_issue["reason"]]
    assert saved["decision"]["conditions"] == independent_issue["conditions"]
    assert saved["draft"]["unresolved_issues"] == [
        "L77 — Site designation: Check the adopted Policies Map for the site's Waterfront Policy Area designation."
    ]


def test_reviewed_fact_surfaces_an_unmentioned_policy_without_blocking_the_draft(tmp_path):
    """A recorded fact can bring a companion policy into view for the agent and officer."""
    from planning.applicability import ApplicabilityRule
    from planning.knowledge import PolicyRecord
    from planning.models import Citation
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    quote = "The layout and movement patterns must work functionally."
    cite = Citation(source_id="design:p1", quote=quote)
    rule = ApplicabilityRule(
        source_sha="design-v1", mode="assess", citations=[cite],
        review_note="Check whether the parking layout works.", review_facts=["access_parking"],
    )
    rule.review_hash = rule.fingerprint()
    bank.records.append(PolicyRecord(
        key="L42", policy_id="design", document_id="design", source_sha="design-v1",
        reference="Policy 42", title="Urban design", role="policy", brief=quote,
        clauses=[cite], source_ids=[cite.source_id], applicability=rule,
    ))
    result, _ = source.dispatch("record_observations", {"facts": []})
    assert result["policy_review_candidates"] == {"L42": [source.case.active_facts()[0].fact_id]}

    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    written = writer.write(Proposal.model_validate(proposal(source)))
    saved = writer.load(written["candidate_id"])["candidate"]
    assert saved["decision"]["decision"] == "approve"
    assert saved["policy_dispositions"]["L42"] == "U"
    assert saved["draft"]["unresolved_issues"] == ["L42 — Review Policy 42 against the recorded case facts. Check whether the parking layout works."]


@pytest.mark.parametrize(("activity", "should_remind"), [
    ("advertisement", True),
    ("housing_conversion", False),
])
def test_scope_based_reminder_requires_a_matching_activity(tmp_path, activity, should_remind):
    """An activity label is useful only when its value satisfies the reviewed scope."""
    from planning.applicability import ApplicabilityRule, ScopePredicate
    from planning.knowledge import PolicyRecord
    from planning.logic import Logic
    from planning.models import Citation

    _, bank, source = prepared(tmp_path)
    bank.fact_definitions["routing.activities"] = FactDefinition(
        key="routing.activities", value_type="list[text]",
    )
    cite = Citation(source_id="signs:p1", quote="Proposals for advertisements will be assessed.")
    rule = ApplicabilityRule.model_validate({
        "source_sha": "signs-v1", "mode": "assess", "citations": [cite],
        "review_note": "Check visual impact and highway safety for the sign.",
        "review_on_scope_match": True,
        "condition": Logic(op="atom", atom_id="activity", children=[], citations=[cite]),
        "predicates": {"activity": ScopePredicate(
            fact_key="routing.activities", subject="proposal", scenario="proposed",
            basis="complete_proposal_scope", operator="contains_any", expected=["advertisement"],
        )},
    })
    rule.review_hash = rule.fingerprint()
    bank.records.append(PolicyRecord(
        key="L49", policy_id="signs", document_id="signs", source_sha="signs-v1",
        reference="Policy 49", title="Advertisements", role="policy", brief=cite.quote,
        clauses=[cite], source_ids=[cite.source_id], applicability=rule,
    ))
    handle = next(k for k, c in source.anchors.items() if c.source_id == "c:p1")
    observation = {
        "definition_key": "routing.activities", "subject": "proposal",
        "scenario": "proposed", "basis": "complete_proposal_scope", "value": [activity],
        "unit": "", "explanation": "Activity in the application", "supersedes": [],
        "status": "observed", "citations": [{"source_id": handle, "quote": "", "visual": False}],
    }
    result, _ = source.dispatch("record_observations", {"facts": [observation]})

    assert not result["rejected"]
    assert len(result["fact_ids"]) == 1
    expected = {"L49": result["fact_ids"]} if should_remind else {}
    assert result.get("policy_review_candidates", {}) == expected


def test_refusal_tool_requires_real_condition_option_and_source_judgment(tmp_path):
    """Missing evidence cannot silently become an established adverse finding."""
    assert importlib.util.find_spec("planning.officer"), "Missing SDK officer workflow"
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    value = proposal(source)
    value["decision"] = "refuse"
    value["issues"][0].update(resolution="unresolved_material", condition_sources=[], conditions=[], evidence_status="missing", condition_option="", condition_judgment="")
    with pytest.raises(ValueError, match="condition"):
        writer.write(Proposal.model_validate(value))


@pytest.mark.parametrize("changed_source", [False, True])
def test_sdk_investigator_reads_records_and_exports_exact_tool_revision(tmp_path, monkeypatch, changed_source):
    """Exercise SDK tool continuations and real export with only provider I/O replaced."""
    import asyncio
    import hashlib

    import pymupdf
    from test_planning_sdk import setup_engine
    from test_planning_sdk import tool_call as raw_tool_call

    from planning import officer
    from planning.llm import RunLimits

    store, bank = setup(tmp_path)
    bank.fact_definitions["routing.activities"] = FactDefinition(
        key="routing.activities", value_type="list[text]", scope="proposal",
    )
    application = tmp_path / "data/doncaster/applications/case-001/application.pdf"
    policy = tmp_path / "data/local_policy/policy.pdf"
    for key, kind, case, path in (("c", "case", "case-001", application), ("p", "policy", None, policy)):
        path.parent.mkdir(parents=True)
        text = store.document_pages(key)[0]["text"]
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_textbox((30, 30, 540, 120), text)
            pdf.save(path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        store.put_document(key, kind, case, str(path), sha, 1)
        store.put_page(key, 1, text)
    source_sha = store.documents(kind="case", case_id="case-001")[0]["sha"]
    bank.source_manifest["p"] = bank.records[0].source_sha = sha
    bank.fact_definitions["access_parking"] = FactDefinition(key="access_parking", value_type="text", scope="building and revision")
    monkeypatch.setattr(officer, "validate_policy_knowledge", lambda *args: None)
    calls = []
    written = {}
    original_write = officer.DraftRepository.write

    def tool_call(name, arguments):
        response = raw_tool_call(name, arguments)
        response.output[0].id = "fc_" + str(len(calls))
        response.output[0].call_id = "call_" + str(len(calls))
        return response

    def remember(self, value):
        result = original_write(self, value)
        written.update(result)
        if changed_source:
            with pymupdf.open(application) as pdf:
                pdf[0].insert_text((60, 170), "Revised parking plan")
                pdf.saveIncr()
        return result

    monkeypatch.setattr(officer.DraftRepository, "write", remember)
    observation = {"definition_key": "access_parking", "subject": "building", "scenario": "proposed", "value": "One parking space", "unit": "", "basis": "written application", "status": "reported", "citations": [{"source_id": "T0002", "quote": "", "visual": False}], "explanation": "Written original", "supersedes": []}

    async def create(**request):
        calls.append(request)
        assert request["max_output_tokens"] == 128000
        assert not list((tmp_path / "runs").glob("*/decision.json"))
        assert [t["name"] for t in request["tools"]] == ["inspect_sources", "search_sources", "lookup_site_constraints", "record_observations", "write_draft"]
        if len(calls) == 1:
            payload = json.loads(request["input"][0]["content"])
            activity = payload["shared_fact_definitions"]["routing.activities"]
            assert (activity["scope"], activity["scenario"], activity["basis"]) == (
                "proposal", "proposed", "complete_proposal_scope",
            )
            assert {"food_drink_use_change", "hmo_expansion", "advertisement"} <= set(activity["allowed_values"])
            skill = officer.ASSESSMENT_SKILL_PATH.read_text().strip()
            assert skill in request["instructions"]
            for guidance in (
                "## Officer experience",
                "Take responsibility for a practical planning recommendation",
                "Compare the permitted operation with the existing position",
                "Give current specialist advice weight within its remit",
                "Weigh converging evidence before asking for a new report",
                "A credible applicant account can support a planning judgment",
                "Test a workable package of conditions before settling on refusal",
                "Test whether each condition material to the recommendation would work in practice",
                "Distinguish the draft recommendation from readiness to issue permission",
                "Minded to approve on contextual evidence",
                "Evidence that changes the judgment",
                "Keep the favourable findings in a refusal",
                "Accept a modest change on its merits",
                "Ask for the smallest clarification that could change the recommendation",
            ):
                assert guidance in request["instructions"]
            assert "decision_matrix" not in payload
            assert payload["case_knowledge_mode"] == "cold_originals"
            assert "facts" not in payload["case"]
            return tool_call("inspect_sources", json.dumps({"policy_keys": ["L01"], "source_ids": ["c:p1"], "image_ids": []}))
        if len(calls) == 2:
            return tool_call("record_observations", json.dumps({"facts": [observation]}))
        assert len(calls) == 3, "An accepted candidate completes the one-officer assessment"
        from planning.knowledge import CaseFact
        fact_id = CaseFact.model_validate(store.distillation("case-001", "c", source_sha)["facts"][0]).fact_id
        value = {"decision": "approve", "summary": "Acceptable parking", "issues": [{"question": "Is parking adequate?", "policy_keys": ["L01"], "fact_ids": [fact_id], "evidence_status": "supported", "analysis": "The original establishes one space.", "condition_option": "Retain it", "condition_judgment": "Feasible and enforceable", "resolution": "conditionable", "condition_sources": ["T0002"], "reason": "The proposal provides the required parking.", "conditions": ["Keep the provided parking space available."], "citations": [{"source_id": h, "quote": "", "visual": False} for h in ["T0001", "T0002"]], "source_check": "Compared the original application and governing clause."}], "unresolved_issues": [], "hmo_checks": []}
        return tool_call("write_draft", json.dumps({"proposal": value}))

    async def post(*args, **kwargs):
        return {}

    engine = setup_engine(tmp_path, create, post)
    engine.store = store
    limits = RunLimits()
    if changed_source:
        with pytest.raises(ValueError, match="Case sources changed"):
            asyncio.run(officer.run_assessment(tmp_path, store, engine, "case-001", bank, limits=limits))
        assert written
        assert not list((tmp_path / "runs").glob("*/decision.json"))
        return
    result = asyncio.run(officer.run_assessment(tmp_path, store, engine, "case-001", bank, limits=limits))
    assert limits.requests == 3
    assert result["config"]["assessment_skill"]["version"] == "v4.3"
    assert result["candidate_id"] == written["candidate_id"]
    assert result["candidate_sha256"] == written["sha256"]
    folder = tmp_path / "runs" / result["run_id"]
    assert json.loads((folder / "decision.json").read_text()) == result["draft"]["decision"]
    report = (folder / "report.md").read_text()
    assert "Resolution: conditionable" in report
    assert "Condition evidence — application.pdf" in report
    assert result["source_checks"]["independent_verifier"] is False
    assert result["draft"]["decision"]["decision"] == "approve"
    assert result["trace"]["destination"] == "local"
    assert result["trace"]["provider_export"] is False
    assert "trace_url" not in result["trace"]
    assert result["case_knowledge"]["facts"]
    assert store.db.execute("select status from runs").fetchone()[0] == "completed"


def test_refusal_ground_cannot_disappear_from_export_or_hide_blank_conditions(tmp_path):
    """A favourable paragraph cannot stand in for the actual refusal reason."""
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    value = proposal(source)
    adverse = dict(value["issues"][0], reason="", resolution="unresolved_material", condition_sources=[], conditions=[])
    value["decision"] = "refuse"
    value["issues"][0]["conditions"] = []
    value["issues"].append(adverse)
    with pytest.raises(ValueError, match="reason"):
        writer.write(Proposal.model_validate(value))
    value = proposal(source)
    value["issues"][0]["conditions"] = [" "]
    with pytest.raises(ValueError, match="condition"):
        writer.write(Proposal.model_validate(value))


def test_refusal_export_preserves_all_independent_grounds_and_other_findings(tmp_path):
    """Export decisive grounds and established context, and keep open checks in the review."""
    from planning.officer import DraftRepository, Proposal

    store, bank, source = prepared(tmp_path)
    writer = DraftRepository(store, bank, source, tmp_path / "runs/run_fixture")
    value = proposal(source)
    value["decision"] = "refuse"
    value["issues"][0]["conditions"] = []
    issue = value["issues"][0]
    value["issues"].extend([
        dict(issue, question="Is the existing use acceptable in principle?", resolution="resolved", condition_sources=[], reason="The use is acceptable in principle."),
        dict(issue, question="First unresolved concern", resolution="unresolved_material", condition_sources=[], reason="First material refusal ground"),
        dict(issue, question="Unconfirmed minor detail", resolution="unresolved_non_decisive", condition_sources=[], reason="Clarify this with the applicant"),
        dict(issue, question="Second unresolved concern", resolution="unresolved_material", condition_sources=[], reason="Second material refusal ground"),
    ])
    written = writer.write(Proposal.model_validate(value))
    saved = writer.load(written["candidate_id"])["candidate"]
    assert saved["decision"]["reasons"] == [
        "First material refusal ground",
        "Second material refusal ground",
        "The use is acceptable in principle.",
    ]
    assert [issue["question"] for issue in saved["issues"]] == [issue["question"] for issue in value["issues"]]


def test_investigator_output_without_a_saved_candidate_never_exports_a_decision(tmp_path, monkeypatch):
    """An SDK prose response cannot bypass the checked tool-written candidate."""
    import asyncio

    from test_planning_sdk import reply, setup_engine

    from planning import officer
    from planning.llm import RunLimits

    store, bank = setup(tmp_path)
    monkeypatch.setattr(officer, "validate_policy_knowledge", lambda *args: None)

    async def response(**request):
        return reply()

    engine = setup_engine(tmp_path, response)
    engine.store = store
    with pytest.raises(ValueError, match="without a valid tool-written draft"):
        asyncio.run(officer.run_assessment(tmp_path, store, engine, "case-001", bank, limits=RunLimits(budget_usd=1)))
    folder = next((tmp_path / "runs").iterdir())
    assert not (folder / "decision.json").exists()
    assert not (folder / "assessment.json").exists()
    assert not (folder / "candidates").exists()
    assert (folder / "trace.json").is_file()
    assert store.db.execute("SELECT status FROM runs").fetchone()[0] == "failed"
