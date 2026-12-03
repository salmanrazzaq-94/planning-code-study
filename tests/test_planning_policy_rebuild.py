"""Rebuild the policy bank from original sources with the shipped seed unavailable."""

import asyncio
import json
import shutil
import socket
from pathlib import Path

from test_planning_sdk import reply, setup_engine, tool_call
from typer.testing import CliRunner

from planning.cli import app
from planning.knowledge import assemble_policy_knowledge, fingerprint, read_knowledge
from planning.store import Store


def test_fresh_policy_bank_serves_assessment_without_seed(tmp_path, monkeypatch):
    """A fresh build admits the same canonical policies, citations and reviewed gates."""
    root = Path(__file__).resolve().parents[1]
    for path in (
        "data/local_policy",
        "data/national_policy",
        "config",
        "artifacts/external_source_reviews",
    ):
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(root / path, dest)
    monkeypatch.chdir(tmp_path)

    def deny(*args, **kwargs):
        raise AssertionError("Offline reconstruction attempted provider access")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr("planning.config.dotenv_values", deny)
    runner = CliRunner()
    prepared = runner.invoke(app, ["prepare-knowledge", "--rebuild"])
    assert prepared.exit_code == 0, repr(prepared.exception)
    assert json.loads(prepared.stdout)["paid_calls"] == 0
    artifact = tmp_path / "runtime/planning/policy_knowledge.json"
    first = artifact.read_bytes()
    assert runner.invoke(app, ["prepare-knowledge", "--rebuild"]).exit_code == 0
    assert artifact.read_bytes() == first

    store = Store(artifact.parent / "planning.sqlite3")
    bank = read_knowledge(tmp_path, store)
    assert not store.documents(kind="case")
    seeded = assemble_policy_knowledge(root, store)
    assert len(bank.records) == len(seeded.records) == 111
    assert bank.source_manifest == seeded.source_manifest
    assert bank.source_sections == seeded.source_sections
    assert bank.fact_definitions == seeded.fact_definitions
    assert sum("routing_hint" in row for row in seeded.inventory(compact=True)) == 90
    assert bank.inventory(compact=True) == [
        {k: v for k, v in row.items() if k != "routing_hint"}
        for row in seeded.inventory(compact=True)
    ]
    for actual, expected in zip(bank.records, seeded.records, strict=True):
        assert actual.model_dump(
            exclude={"brief", "routing_hint"}
        ) == expected.model_dump(exclude={"brief", "routing_hint"})
    assert next(p for p in bank.records if p.key == "L09").evidence_requirements
    from planning.investigation import SourceInvestigationTools
    from planning.knowledge import case_knowledge

    tools = SourceInvestigationTools(store, case_knowledge(store, "case-002"), bank, "preview")
    inspected, _ = tools.inspect(["L09", "L57"], [], [])
    windows = {p["key"]: {page["page"] for page in p["original_pages"]} for p in inspected["policies"]}
    assert 68 in windows["L09"]
    assert 166 in windows["L57"]
    proposals = []
    for policy in seeded.records:
        if hint := policy.routing_hint:
            proposals.append(
                {
                    "policy_key": policy.key,
                    "source_sha": policy.source_sha,
                    "routing_hint": hint.model_dump(),
                    "review_hints": [
                        {
                            "fact_key": "noise_emissions",
                            "source_id": hint.source_id,
                            "quote": hint.quote,
                        }
                    ]
                    if policy.key == "L54"
                    else [],
                }
            )
    author_output = tmp_path / "policy-author-output.json"
    bundle = {
        "version": "policy-author-output-v1",
        "fact_dictionary_sha": fingerprint(
            {key: value.model_dump() for key, value in bank.fact_definitions.items()}
        ),
        "policies": proposals,
    }
    author_output.write_text(json.dumps(bundle))
    imported = runner.invoke(
        app, ["prepare-knowledge", "--rebuild", "--author-output", str(author_output)]
    )
    assert imported.exit_code == 0, repr(imported.exception)
    assert json.loads(imported.stdout)["paid_calls"] == 0
    annotated = read_knowledge(tmp_path, store)
    authored = next(p for p in annotated.records if p.key == "L54")
    baseline = next(p for p in bank.records if p.key == "L54")
    assert authored.applicability == baseline.applicability
    assert authored.draft_review_hints[0].fact_key == "noise_emissions"
    assert len(annotated.records) == 111
    approved_output = artifact.read_bytes()
    target = next(item for item in proposals if item["policy_key"] == "L54")
    target["review_hints"][0]["quote"] = (
        "A made-up sentence that was never in the policy."
    )
    author_output.write_text(json.dumps(bundle))
    invalid = runner.invoke(
        app, ["prepare-knowledge", "--rebuild", "--author-output", str(author_output)]
    )
    assert invalid.exit_code != 0
    assert artifact.read_bytes() == approved_output
    case = "data/doncaster/applications/case-002"
    shutil.copytree(root / case, tmp_path / case)
    result = runner.invoke(app, ["assess", "case-002", "--dry-run"])
    assert result.exit_code == 0, repr(result.exception)
    assert json.loads(result.stdout)["canonical_policy_records"] == 111


def test_author_sdk_routes_only_on_the_supported_fact_and_preserves_scope(tmp_path):
    """The SDK author reads policy-only sources and its notes suggest review."""
    from planning.applicability import (
        ApplicabilityRule,
        ReviewFactFilter,
        policy_review_candidates,
        reviewed_selection,
    )
    from planning.knowledge import (
        CaseFact,
        CaseKnowledge,
        FactDefinition,
        PolicyKnowledge,
        PolicyRecord,
    )
    from planning.llm import RunLimits
    from planning.models import Citation
    from planning.policy_author import author_policy_notes

    quote = "Housing extensions should respect the surrounding character."
    calls = []

    async def provider_fixture(**request):
        calls.append(request)
        assert "PRIVATE_CASE_MARKER" not in json.dumps(request)
        if len(calls) == 1:
            return tool_call("read_policy_pages", '{"source_ids":["case:p1"]}')
        assert "outside this policy batch" in json.dumps(request["input"])
        note = {
            "policies": [
                {
                    "policy_key": "L01",
                    "source_sha": "policy-sha",
                    "routing_hint": {
                        "text": "Review housing extensions.",
                        "source_id": "policy:p1",
                        "quote": quote,
                    },
                    "review_hints": [
                        {
                            "fact_key": "routing.activities",
                            "source_id": "policy:p1",
                            "quote": quote,
                            "expected": "housing_extension",
                            "scenario": "proposed",
                        }
                    ],
                }
            ],
        }
        return reply(
            [
                {
                    "type": "message",
                    "id": "msg_notes",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps(note),
                            "annotations": [],
                        }
                    ],
                }
            ]
        )

    engine = setup_engine(tmp_path, provider_fixture)
    engine.store.put_document("policy", "policy", None, "policy.pdf", "policy-sha", 1)
    engine.store.put_page("policy", 1, quote)
    engine.store.put_document("case", "case", "case-001", "case.pdf", "case-sha", 1)
    engine.store.put_page("case", 1, "PRIVATE_CASE_MARKER")
    bank = PolicyKnowledge(
        source_manifest={"policy": "policy-sha"},
        fact_definitions={
            "routing.activities": FactDefinition(
                key="routing.activities", value_type="list[text]"
            )
        },
        records=[
            PolicyRecord(
                key="L01",
                policy_id="policy-1",
                document_id="policy",
                source_sha="policy-sha",
                reference="Policy 1",
                title="Policy 1",
                role="policy",
                brief="Policy 1",
                clauses=[Citation(source_id="policy:p1", quote=quote)],
                source_ids=["policy:p1"],
            )
        ],
    )
    limits = RunLimits()
    annotated, notes = asyncio.run(author_policy_notes(engine, bank, limits))
    assert notes.policies[0].review_hints[0].quote == quote
    assert len(calls) == limits.requests == 2
    assert bank.records[0].routing_hint is None
    fact = CaseFact(
        definition_key="routing.activities",
        subject="proposal",
        scenario="proposed",
        value=["housing_extension"],
        status="observed",
        citations=[Citation(source_id="case:p1")],
    )
    case = CaseKnowledge(case_id="case-001", documents=[], facts=[fact])
    fixed, proofs = reviewed_selection(case, annotated)
    assert fixed == {}
    assert policy_review_candidates(case, annotated, fixed, proofs) == {
        "L01": [fact.fact_id]
    }
    case.facts = [fact.model_copy(update={"value": ["housing_conversion"]})]
    assert policy_review_candidates(case, annotated, fixed, proofs) == {}

    rule = ApplicabilityRule(
        source_sha="policy-sha",
        mode="assess",
        citations=[Citation(source_id="policy:p1", quote=quote)],
        review_note="Use the reviewed scenario filter for this fact type.",
        review_facts=["routing.activities"],
        review_fact_filters={"routing.activities": ReviewFactFilter(scenario="existing")},
    )
    rule.review_hash = rule.fingerprint()
    annotated.records[0].applicability = rule
    case.facts = [fact]
    fixed, proofs = reviewed_selection(case, annotated)
    assert policy_review_candidates(case, annotated, fixed, proofs) == {}


def test_policy_authoring_honours_local_paid_run_lock(tmp_path, monkeypatch):
    """The marker stops live authoring before model or credential setup."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".PAID_RUNS_DISABLED").touch()
    result = CliRunner().invoke(app, ["prepare-knowledge", "--rebuild", "--live"])
    assert result.exit_code != 0
    assert "Live policy authoring is disabled in this checkout" in result.stderr
