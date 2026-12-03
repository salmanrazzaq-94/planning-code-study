"""Exercise one actual case on a new SQLite database with provider I/O replaced."""

import hashlib
import json
import socket
from pathlib import Path
from types import SimpleNamespace

from test_planning_sdk import tool_call
from typer.testing import CliRunner

from planning import config
from planning.cli import app
from planning.store import Store


def test_empty_case_cannot_reach_provider_with_existing_case_data(tmp_path, monkeypatch):
    """A blank selector cannot expand the scope of an assessment."""
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    runtime = tmp_path / "runtime"
    runner = CliRunner()
    assert runner.invoke(app, ["prepare-knowledge", "--runtime", str(runtime)]).exit_code == 0
    store = Store(runtime / "planning.sqlite3")
    store.put_document("other", "case", "case-001", "other.pdf", "current", 1)
    assert store.documents(kind="case", case_id="") == []
    result = runner.invoke(app, ["assess", "", "--runtime", str(runtime), "--dry-run"])
    assert result.exit_code == 2
    assert "case ID" in result.output


def test_score_saved_reviews_without_model(tmp_path, monkeypatch):
    """Score labelled drafts and keep withheld outcomes out of the denominator."""
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)

    def denied(*args, **kwargs):
        raise AssertionError("Saved-draft evaluation attempted model access")

    monkeypatch.setattr("planning.cli.create_model", denied)
    approve = {"decision": "approve", "reasons": ["Sample reason"], "conditions": ["Sample condition"]}
    draft = tmp_path / "assessment.json"
    draft.write_text(json.dumps({
        "run_id": "fixture-003",
        "case_id": "case-003",
        "draft": {"decision": approve},
        "case_knowledge": {"documents": [], "facts": [{"status": "unknown"}]},
    }))
    review = tmp_path / "opinion.json"
    review.write_text(json.dumps({
        "run_id": "fixture-006",
        "case_id": "case-006",
        "opinion": approve,
    }))
    result = CliRunner().invoke(app, ["evaluate", str(draft), str(review)])
    assert result.exit_code == 0, repr(result.exception)
    result = json.loads(result.output)
    assert result["reference_matches"] == result["reference_comparisons"] == 1
    assert result["provider_requests"] == 0
    development, holdout = result["runs"]
    assert development["ledger"]["observations"] == {"unknown": 1}
    assert development["comparison"]["decision_match"] == 1
    assert holdout["comparison"] is None


def test_assess_cli_from_originals_exports_the_exact_candidate(tmp_path, monkeypatch):
    """Real preparation, source tools, admission, draft writing and local tracing."""
    root = Path(__file__).resolve().parents[1]
    runtime = tmp_path / "new-runtime"
    runtime.mkdir()
    database = runtime / "planning.sqlite3"
    assert not database.exists()
    monkeypatch.chdir(root)

    def denied(*args, **kwargs):
        raise AssertionError("Fixture attempted network or credential access")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(config, "dotenv_values", denied)
    monkeypatch.setattr(config.requests, "get", denied)
    monkeypatch.setattr(config, "AsyncOpenAI", denied)
    runner = CliRunner()
    bank_path = runtime / "policy_knowledge.json"
    assert not bank_path.exists()
    prepared = runner.invoke(app, ["prepare-knowledge", "--runtime", str(runtime)])
    assert prepared.exit_code == 0, repr(prepared.exception)
    assert json.loads(prepared.output)["canonical_policies"] == 111
    assert bank_path.is_file()
    monkeypatch.setenv("OPENAI_API_KEY", "offline-fixture")

    calls = []
    parking_page = None
    form_page = None
    policy = "L13"
    expected = {
        "decision": "approve",
        "reasons": ["This is an offline fixture decision exercising the required output format."],
        "conditions": ["Retain two parking spaces for first-floor use."],
    }

    def invoke(name, arguments):
        response = tool_call(name, json.dumps(arguments))
        response.output[0].id = f"fc_cli_{len(calls)}"
        response.output[0].call_id = f"call_cli_{len(calls)}"
        return response

    def tool_result(name):
        store = Store(database)
        try:
            events = store.db.execute(
                "SELECT data FROM events WHERE stage = 'officer.source_tool'"
            )
            return next(event["result"] for (body,) in events if (event := json.loads(body))["name"] == name)
        finally:
            store.db.close()

    async def create(**request):
        nonlocal parking_page, form_page
        calls.append(request)
        assert request["store"] is False
        assert {t["name"] for t in request["tools"]} == {
            "inspect_sources", "search_sources", "lookup_site_constraints", "record_observations", "write_draft"
        }
        if len(calls) == 1:
            payload = json.loads(request["input"][0]["content"])
            assert payload["case"]["case_id"] == "case-003"
            assert "facts" not in payload["case"]
            catalogue = {row["key"]: row for row in payload["policy_inventory"]}
            assert len(catalogue) == 111
            # Hints need to be visible before the investigator opens any policy.
            hint = catalogue["L44"]["routing_hint"]
            assert "neighbour" in hint and "privacy" in hint
            assert len(hint) <= 220
            assert set(catalogue["L44"]) == {"key", "reference", "title", "role", "routing_hint"}
            documents = {d["filename"]: d for d in payload["documents"]}
            assert set(documents) == {
                f.name for f in (root / "data/doncaster/applications/case-003").glob("*.pdf")
            }
            parking_page = documents["parking-arrangements-extract.pdf"]["pages"][0]["source_id"]
            form_page = documents["application_form_no_personal_data.pdf"]["pages"][0]["source_id"]
            pages = [p for d in documents.values() for p in d["pages"]]
            return invoke("inspect_sources", {
                "policy_keys": [policy],
                "source_ids": [p["source_id"] for p in pages if not p["requires_image"]],
                "image_ids": [p["source_id"] for p in pages if p["requires_image"]],
            })
        source = tool_result("inspect_sources")
        parking = next(
            s["handle"] for s in source["source_spans"]
            if s["source_id"] == parking_page and "20 unmarked car-parking spaces" in s["quote"]
        )
        cited_parking = {"source_id": parking, "quote": "", "visual": False}
        if len(calls) == 2:
            assert "data:image/jpeg;base64," in json.dumps(request["input"])
            form = next(
                s["handle"] for s in source["source_spans"]
                if s["source_id"] == form_page and "ZZ46 0BG" in s["quote"]
            )
            return invoke("lookup_site_constraints", {"postcode": "ZZ46 0BG", "source_handle": form})
        if len(calls) == 3:
            lookup = tool_result("lookup_site_constraints")
            assert lookup["form_source_id"] == form_page
            assert lookup["status"] == "constraints_flagged"
            assert lookup["constraints"]["flood_risk_level"] == [2]
            return invoke("record_observations", {"facts": [{
                "definition_key": "access_parking",
                "subject": "rear private yard",
                "scenario": "existing",
                "value": "Applicant reports 20 unmarked parking spaces.",
                "unit": "",
                "basis": "parking arrangements extract",
                "status": "reported",
                "citations": [cited_parking],
                "explanation": "The original extract states the number and location.",
                "supersedes": [],
            }]})
        assert len(calls) == 4
        evidence = tool_result("record_observations")
        assert not evidence["missing_documents"]
        assert not evidence["rejected"]
        assert len(evidence["fact_ids"]) == 1
        policy_handle = source["policies"][0]["clause_handles"][0]
        return invoke("write_draft", {"proposal": {
            "decision": expected["decision"],
            "summary": "Offline CLI fixture",
            "issues": [{
                "question": "How can parking be kept available?",
                "policy_keys": [policy],
                "fact_ids": evidence["fact_ids"],
                "evidence_status": "supported",
                "analysis": "The parking extract describes existing private spaces and proposes allocation.",
                "condition_option": "Allocate two of the existing spaces.",
                "condition_judgment": "The extract identifies the existing capacity on the premises.",
                "resolution": "conditionable",
                "condition_sources": [parking],
                "reason": expected["reasons"][0],
                "conditions": expected["conditions"],
                "citations": [cited_parking, {"source_id": policy_handle, "quote": "", "visual": False}],
                "source_check": "Compared the parking arrangements extract with the operative transport policy.",
            }],
            "unresolved_issues": [],
            "hmo_checks": [],
        }})

    def connect(**kwargs):
        assert kwargs["api_key"] == "offline-fixture"
        assert kwargs["max_retries"] == 0
        return SimpleNamespace(responses=SimpleNamespace(create=create))

    monkeypatch.setattr(config, "AsyncOpenAI", connect)
    result = runner.invoke(app, [
        "assess", "case-003", "--model", "gpt-6.2-sol", "--runtime", str(runtime),
        "--live", "--evaluate",
    ])
    assert result.exit_code == 0, repr(result.exception)
    output = json.loads(result.output)
    folder = runtime / "runs" / output["run_id"]
    assert len(calls) == output["metrics"]["llm_calls"] == 4
    assert json.loads((folder / "decision.json").read_text()) == expected
    assessment = json.loads((folder / "assessment.json").read_text())
    candidate = (folder / "candidates/candidate-001.json").read_bytes()
    assert hashlib.sha256(candidate).hexdigest() == assessment["candidate_sha256"]
    assert json.loads(candidate)["decision"] == expected
    assert assessment["case_knowledge"]["facts"][0]["citations"][0]["source_id"] == parking_page
    assert assessment["evaluation"]["reference_used_only_after_generation"]
    assert assessment["source_checks"]["independent_verifier"] is False
    assert assessment["trace"]["destination"] == "local" and not assessment["trace"]["provider_export"]
    assert (folder / "trace.json").is_file()
    assert output["metrics"]["spending_allowance_usd"] == 5
