"""Local investigation keeps original evidence, scope and canonical observations."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from planning_fixtures import setup

from planning.knowledge import FactDefinition, case_knowledge
from planning.models import Citation


def investigator(tmp_path: Path, *, pages: int = 1) -> Any:
    """Use the real source index and ledger without a model or credentials."""
    from planning.investigation import SourceInvestigationTools

    store, bank = setup(tmp_path)
    bank.fact_definitions["bedroom_count"] = FactDefinition(
        key="bedroom_count", value_type="integer", scope="unit and revision"
    )
    bank.fact_definitions["occupant_count"] = FactDefinition(
        key="occupant_count", value_type="integer", scope="unit and revision"
    )
    if pages > 1:
        store.put_document("c", "case", "case-001", "application.pdf", "case-v1", pages)
        store.put_page("c", 2, "Revision notes: the second page confirms the application scope and explains that no other physical changes are proposed.")
    return SourceInvestigationTools(
        store, case_knowledge(store, "case-001"), bank, "lead-run"
    )


def fact(handle: str, **changes: Any) -> dict[str, Any]:
    """A proposed source observation, with no quotation authored by the model."""
    return {
        "definition_key": "bedroom_count",
        "subject": "building",
        "scenario": "proposed",
        "value": 6,
        "unit": "",
        "basis": "unspecified",
        "status": "reported",
        "citations": [{"source_id": handle, "quote": "", "visual": False}],
        "explanation": "The original reports six bedrooms.",
        "supersedes": [],
        **changes,
    }


def first_handle(tools: Any, source_id: str = "c:p1") -> str:
    """Read original text and return its supplied immutable handle."""
    result, images = tools.inspect([], [source_id], [])
    assert not images
    return str(result["source_spans"][0]["handle"])


def test_full_policy_clauses_and_incorporated_exception_are_never_truncated(tmp_path: Path) -> None:
    """Dropping a late exception or a referenced standard changes the operative rule."""
    tools = investigator(tmp_path)
    requirement = "Housing must meet the standard.\n" + "Supporting operative clause.\n" * 300
    exception = "Except where an independently justified exemption applies."
    tools.store.put_page("p", 1, requirement + exception)
    policy = tools.bank.records[0]
    policy.key = "L45"
    policy.clauses = [Citation(source_id="p:p1", quote=requirement + exception)]
    tools.store.put_document("ndss", "policy", None, "space.xml", "standard-v1", 1)
    tools.store.put_page("ndss", 1, "Space-standard table includes its footnotes and exceptions.")
    tools.bank.source_manifest["ndss"] = "standard-v1"
    tools.bank.source_sections["ndss:incorporated-reference"] = {
        "document_id": "ndss", "source_sha": "standard-v1", "reference": "NDSS",
        "policy_keys": ["L45"], "source_ids": ["ndss:p1"], "visual_sources": [],
    }
    result, images = tools.inspect(["L45"], [], [])
    supplied = "".join(span["quote"] for span in result["source_spans"])
    assert requirement + exception in supplied
    assert "Space-standard table includes its footnotes and exceptions." in supplied
    assert not images
    assert tools.opened_policy_keys == {"L45"}
    assert "ndss:p1" in tools.opened_source_ids


def test_handles_survive_multiple_reads_and_repeats_only_reference_existing_evidence(tmp_path: Path) -> None:
    """Request-local numbering must never overwrite a previous original quote."""
    tools = investigator(tmp_path, pages=2)
    case_handle = first_handle(tools)
    original = tools.anchors[case_handle].model_dump()
    policy_view, _ = tools.inspect(["L01"], [], [])
    clause_handle = policy_view["policies"][0]["clause_handles"][0]
    assert tools.anchors[clause_handle].quote == tools.bank.records[0].clauses[0].quote
    repeat_policy, _ = tools.inspect(["L01"], [], [])
    assert repeat_policy["policies"][0]["clause_handles"] == [clause_handle]
    assert not repeat_policy["source_spans"]
    next_handle = first_handle(tools, "c:p2")
    assert next_handle != case_handle
    assert tools.anchors[case_handle].model_dump() == original
    repeated, images = tools.inspect([], ["c:p1"], [])
    assert repeated["source_spans"] == []
    assert repeated["existing_handles"] == [case_handle]
    assert not images


@pytest.mark.parametrize("escape", ["other:p1", "inactive:p1", "unsupported:p1"])
def test_inspection_rejects_other_cases_inactive_and_non_source_kinds(tmp_path: Path, escape: str) -> None:
    """Source IDs cannot escape the active case, legal policy and fixture scope."""
    tools = investigator(tmp_path)
    tools.store.put_document("other", "case", "case-002", "other.pdf", "v1", 1)
    tools.store.put_page("other", 1, "Another application's private proposal")
    tools.store.put_document("inactive", "case", "case-001", "old.pdf", "v1", 1)
    tools.store.put_page("inactive", 1, "Retired source")
    tools.store.db.execute("UPDATE documents SET active=0 WHERE id='inactive'")
    tools.store.db.commit()
    tools.store.put_document("unsupported", "arbitrary", "case-001", "data.txt", "v1", 1)
    tools.store.put_page("unsupported", 1, "Not an admitted source")
    result, images = tools.dispatch("inspect_sources", {"policy_keys": [], "source_ids": [escape], "image_ids": []})
    assert "error" in result
    assert not images
    assert not tools.anchors


@pytest.mark.parametrize("kind,path", [("fixture", "fixture:lookup"), ("policy", "law.xml")])
def test_only_real_original_pdf_pages_can_be_opened_as_images(tmp_path: Path, kind: str, path: str) -> None:
    """Structured text cannot acquire visual authority through a requested ID."""
    tools = investigator(tmp_path)
    tools.store.put_document("nonpdf", kind, "case-001", path, "v1", 1)
    tools.store.put_page("nonpdf", 1, "Text-only evidence")
    tools.bank.source_manifest["nonpdf"] = "v1"
    result, images = tools.dispatch("inspect_sources", {"policy_keys": [], "source_ids": [], "image_ids": ["nonpdf:p1"]})
    assert "error" in result
    assert not images
    assert not tools.visual_sources
    assert not tools.anchors


def test_image_handles_only_exist_after_original_image_is_actually_supplied(tmp_path: Path) -> None:
    """A failed PDF read cannot satisfy the visual-citation inspection requirement."""
    tools = investigator(tmp_path)
    pdf = pymupdf.open()
    pdf.new_page().insert_text((40, 40), "Six bedrooms")
    path = tmp_path / "drawing.pdf"
    pdf.save(path)
    pdf.close()
    tools.store.put_document("drawing", "case", "case-001", str(path), hashlib.sha256(path.read_bytes()).hexdigest(), 1)
    tools.store.put_page("drawing", 1, "Six bedrooms")
    tools.case.source_manifest["drawing"] = hashlib.sha256(path.read_bytes()).hexdigest()
    result, images = tools.inspect([], [], ["drawing:p1"])
    visual = next(s for s in result["source_spans"] if s["visual"])
    assert tools.visual_sources == {"drawing:p1"}
    assert any(block["type"] == "image_url" for block in images)
    assert tools.anchors[visual["handle"]].visual
    repeated, images = tools.inspect([], [], ["drawing:p1"])
    assert not images
    assert repeated["existing_handles"] == [visual["handle"]]
    tools.store.put_document("bad", "case", "case-001", str(tmp_path / "missing.pdf"), "missing", 1)
    tools.store.put_page("bad", 1, "Unrenderable original")
    tools.case.source_manifest["bad"] = "missing"
    failure, images = tools.dispatch("inspect_sources", {"policy_keys": [], "source_ids": [], "image_ids": ["bad:p1"]})
    assert "error" in failure
    assert not images
    assert "bad:p1" not in tools.visual_sources


def test_repeated_search_does_not_read_or_rebroadcast_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Identical searches cannot loop over the same original text indefinitely."""
    tools = investigator(tmp_path)
    first, _ = tools.dispatch("search_sources", {"query": "bedrooms", "policy": False})
    assert "Six bedrooms" in json.dumps(first)
    handles = list(tools.anchors)

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Repeated search accessed the source index")

    monkeypatch.setattr(tools.store, "search", forbidden)
    monkeypatch.setattr(tools.store, "read_pages", forbidden)
    repeated, images = tools.dispatch("search_sources", {"query": "  BEDROOMS  ", "policy": False})
    assert repeated["existing_handles"] == handles
    assert not repeated["source_spans"]
    assert not images
    assert list(tools.anchors) == handles


def test_new_document_is_only_persisted_when_every_page_was_read(tmp_path: Path) -> None:
    """Partial inspection must not label an unprocessed document fully reviewed."""
    tools = investigator(tmp_path, pages=2)
    handle = first_handle(tools)
    result, images = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    assert len(result["fact_ids"]) == 1
    assert not images
    assert len(tools.case.facts) == 1
    assert tools.store.distillation("case-001", "c", "case-v1") is None
    assert tools.case.missing_documents == ["c"]
    tools.inspect([], ["c:p2"], [])
    result, _ = tools.dispatch("record_observations", {"facts": []})
    saved = tools.store.distillation("case-001", "c", "case-v1")
    assert saved is not None
    assert len(saved["facts"]) == 1
    assert saved["facts"][0]["extraction_lineage"] == ["lead-run:investigation"]
    assert saved["summary"] and saved["lineage"]
    assert {c["source_id"] for c in saved["citations"]} == {"c:p1", "c:p2"}
    assert not tools.case.missing_documents
    assert set(saved).isdisjoint({"decision", "accepted_decision"})


def test_recording_reuses_canonical_ids_and_retains_conflicting_observations(tmp_path: Path) -> None:
    """Lineage must precede IDs; repeated reports must not duplicate the ledger."""
    from planning.investigation import SourceInvestigationTools

    tools = investigator(tmp_path)
    handle = first_handle(tools)
    first, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    canonical = first["fact_ids"][0]
    assert tools.case.facts[0].fact_id == canonical
    repeat, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    assert repeat["fact_ids"] == [canonical]
    assert len(tools.case.facts) == 1
    another = SourceInvestigationTools(tools.store, case_knowledge(tools.store, "case-001"), tools.bank, "different-run")
    assert not another.case.facts
    handle = first_handle(another)
    fresh, _ = another.dispatch("record_observations", {"facts": [fact(handle)]})
    assert fresh["fact_ids"] != [canonical]
    conflicting, _ = another.dispatch("record_observations", {"facts": [fact(handle, value=5)]})
    assert conflicting["fact_ids"] != fresh["fact_ids"]
    assert len(another.case.active_facts()) == 2
    assert another.case.conflicts()


def test_recording_enforces_fact_types_and_units_before_admission(tmp_path: Path) -> None:
    """Only well-formed evidence can reach a policy's evidence checks."""
    tools = investigator(tmp_path)
    for key, kind, unit in [
        ("communal_facilities", "text", ""),
        ("whole_property_accommodation", "text", ""),
        ("floor_area", "number", "m2"),
        ("works_started", "boolean", ""),
        ("routing.activities", "list[text]", ""),
    ]:
        tools.bank.fact_definitions[key] = FactDefinition(key=key, value_type=kind, unit=unit)
    handle = first_handle(tools)
    observations = [
        fact(handle, definition_key=key, value=value, unit=unit)
        for key, value, unit in [
            ("occupant_count", "banana", "m2"),
            ("occupant_count", 6, "m2"),
            ("occupant_count", True, ""),
            ("occupant_count", -2, ""),
            ("communal_facilities", True, ""),
            ("whole_property_accommodation", -2, ""),
            ("floor_area", 26, "ha"),
            ("works_started", "false", ""),
            ("routing.activities", "hmo_expansion", ""),
        ]
    ]
    observations += [
        fact(handle, definition_key=key, value=value, unit=unit)
        for key, value, unit in [
            ("occupant_count", 6, ""),
            ("whole_property_accommodation", "Six rooms and a shared kitchen.", ""),
            ("floor_area", 26.5, "m2"),
            ("works_started", False, ""),
            ("routing.activities", ["hmo_expansion"], ""),
        ]
    ]
    observations.append(fact(handle, definition_key="floor_area", value=None, status="unknown"))
    result, _ = tools.dispatch("record_observations", {"facts": observations})
    assert len(result["rejected"]) == 9
    assert len(result["fact_ids"]) == 6
    assert tools.case.facts[-1].status == "unknown"
    assert len(tools.store.distillation("case-001", "c", "case-v1")["facts"]) == 6


@pytest.mark.parametrize("supersedes", ["unknown", "cross-scope"])
def test_invalid_supersession_is_quarantined_and_original_fact_remains_active(tmp_path: Path, supersedes: str) -> None:
    """An update cannot erase another measurement scope or an unknown fact."""
    tools = investigator(tmp_path)
    handle = first_handle(tools)
    original, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    prior = original["fact_ids"][0]
    proposed = fact(handle, value=8, supersedes=["missing" if supersedes == "unknown" else prior])
    if supersedes == "cross-scope":
        proposed["definition_key"] = "occupant_count"
    rejected, _ = tools.dispatch("record_observations", {"facts": [proposed]})
    assert rejected["fact_ids"] == []
    assert rejected["rejected"]
    assert [f.fact_id for f in tools.case.active_facts()] == [prior]
    assert len(tools.store.distillation("case-001", "c", "case-v1")["facts"]) == 1
    assert tools.store.db.execute("SELECT COUNT(*) FROM events WHERE stage='investigation.rejected_fact_update'").fetchone()[0] == 1


@pytest.mark.parametrize("bad_cite", [
    {"source_id": "T9999", "quote": "", "visual": False},
    {"source_id": "T0001", "quote": "", "visual": True},
    {"source_id": "T0001", "quote": "Six bedrooms", "visual": False},
])
def test_recording_blocks_unknown_handles_modality_changes_and_generated_quotes(tmp_path: Path, bad_cite: dict[str, Any]) -> None:
    """The model can select supplied handles but cannot manufacture source authority."""
    tools = investigator(tmp_path)
    first_handle(tools)
    result, images = tools.dispatch("record_observations", {"facts": [fact("unused", citations=[bad_cite])]})
    assert result.get("error") or result.get("rejected")
    assert not result.get("fact_ids")
    assert not tools.case.facts
    assert not images


def test_policy_citations_cannot_establish_case_observations(tmp_path: Path) -> None:
    """A requirement from a policy is not a measured fact about an application."""
    tools = investigator(tmp_path)
    result, _ = tools.inspect(["L01"], [], [])
    handle = result["source_spans"][0]["handle"]
    result, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    assert result.get("error") or result.get("rejected")
    assert not tools.case.facts


def test_same_handle_cannot_silently_transfer_to_a_new_original_version(tmp_path: Path) -> None:
    """Retained handles describe the supplied source version, not a later replacement."""
    tools = investigator(tmp_path)
    handle = first_handle(tools)
    tools.store.put_document("c", "case", "case-001", "application.pdf", "case-v2", 1)
    tools.store.put_page("c", 1, tools.anchors[handle].quote + " New source revision.")
    result, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    assert not result.get("fact_ids")
    assert result.get("rejected") or result.get("error")
    assert not tools.case.facts


def test_stale_incorporated_standard_is_not_admitted_by_its_current_document_only(tmp_path: Path) -> None:
    """A reviewed section must still name the current admitted original revision."""
    tools = investigator(tmp_path)
    tools.bank.source_sections["p:standard"] = {
        "document_id": "p", "source_sha": "previous-policy",
        "reference": "Incorporated standard", "policy_keys": ["L01"],
        "source_ids": ["p:p1"],
    }
    result, images = tools.dispatch("inspect_sources", {"policy_keys": ["L01"], "source_ids": [], "image_ids": []})
    assert result.get("error")
    assert not images
    assert not tools.anchors


def test_empty_scanned_page_requires_its_real_image_for_a_complete_review(tmp_path: Path) -> None:
    """An empty text extraction does not prove the model inspected the PDF page."""
    tools = investigator(tmp_path, pages=2)
    tools.store.put_page("c", 2, "")
    tools.inspect([], ["c:p1", "c:p2"], [])
    result, _ = tools.dispatch("record_observations", {"facts": []})
    assert result["missing_documents"] == ["c"]
    assert tools.store.distillation("case-001", "c", "case-v1") is None


def test_record_batch_rolls_back_documents_and_in_memory_facts_on_storage_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A storage failure cannot publish a document ledger or canonical ID halfway."""
    tools = investigator(tmp_path)
    handle = first_handle(tools)

    def fail(case_id: str, documents: list[dict[str, Any]]) -> None:
        raise RuntimeError("SQLite write interrupted")

    monkeypatch.setattr(tools.store, "save_distillations", fail)
    result, _ = tools.dispatch("record_observations", {"facts": [fact(handle)]})
    assert result.get("error")
    assert not tools.case.facts
    assert tools.store.distillation("case-001", "c", "case-v1") is None


def test_policy_reference_opens_its_exact_appendix_without_an_explicit_key_binding(tmp_path: Path) -> None:
    """Appendices named by an operative clause belong to the original policy evidence."""
    tools = investigator(tmp_path)
    tools.store.put_page("p", 1, "New dwellings must meet Appendix 12 parking standards.")
    tools.bank.records[0].clauses = [Citation(source_id="p:p1", quote="New dwellings must meet Appendix 12 parking standards.")]
    tools.store.put_document("appendix", "policy", None, "appendix.pdf", "appendix-v1", 1)
    tools.store.put_page("appendix", 1, "Appendix 12: parking standards, exceptions and notes.")
    tools.bank.source_manifest["appendix"] = "appendix-v1"
    tools.bank.source_sections["appendix:12"] = {
        "document_id": "appendix", "source_sha": "appendix-v1", "reference": "Appendix 12",
        "source_ids": ["appendix:p1"],
    }
    result, _ = tools.inspect(["L01"], [], [])
    assert "Appendix 12: parking standards, exceptions and notes." in json.dumps(result)
    assert "appendix:p1" in tools.opened_source_ids


@pytest.mark.parametrize("location", ["policy", "section"])
def test_case_text_cannot_be_relabelled_as_a_policy_or_incorporated_standard(tmp_path: Path, location: str) -> None:
    """A reviewed policy identity cannot transfer authority to an unrelated source."""
    tools = investigator(tmp_path)
    if location == "policy":
        tools.bank.records[0].clauses = [Citation(source_id="c:p1", quote="Six bedrooms.")]
    else:
        tools.bank.source_sections["p:standard"] = {
            "document_id": "p", "source_sha": "policy-v1", "reference": "Standard",
            "policy_keys": ["L01"], "source_ids": ["c:p1"],
        }
    result, images = tools.dispatch("inspect_sources", {"policy_keys": ["L01"], "source_ids": [], "image_ids": []})
    assert result.get("error")
    assert not images
    assert not tools.anchors


def test_non_pdf_bytes_cannot_acquire_pdf_modality_from_the_filename(tmp_path: Path) -> None:
    """PyMuPDF's broad format support must not admit a renamed image as a PDF original."""
    tools = investigator(tmp_path)
    pdf = pymupdf.open()
    page = pdf.new_page()
    path = tmp_path / "renamed.pdf"
    path.write_bytes(page.get_pixmap().tobytes("png"))
    pdf.close()
    tools.store.put_document("renamed", "case", "case-001", str(path), hashlib.sha256(path.read_bytes()).hexdigest(), 1)
    tools.store.put_page("renamed", 1, "Not a PDF")
    result, images = tools.dispatch("inspect_sources", {"policy_keys": [], "source_ids": [], "image_ids": ["renamed:p1"]})
    assert result.get("error")
    assert not images
    assert not tools.visual_sources
    assert not tools.anchors


def test_drawing_text_alone_cannot_complete_document_review(tmp_path):
    """Text labels on a plan do not show its spatial arrangement."""
    tools = investigator(tmp_path)
    tools.store.db.execute("UPDATE documents SET path='Proposed_Floor_Plans.pdf' WHERE id='c'")
    tools.store.db.commit()
    tools.inspect([], ["c:p1"], [])
    result, _ = tools.dispatch("record_observations", {"facts": []})
    assert result["missing_documents"] == ["c"]
    assert not tools.store.distillation("case-001", "c", "case-v1")


@pytest.mark.parametrize("complete", [True, False])
def test_incorporated_reference_is_admitted_once_its_originals_are_supplied(tmp_path, complete):
    """An incorporated standard should not cost a second lookup for the same content."""
    tools = investigator(tmp_path)
    standard = "Use the full table and the listed alternative compliance routes."
    tools.store.put_document("standard", "policy", None, "standard.pdf", "standard-v1", 2)
    tools.store.put_page("standard", 1, standard)
    tools.store.put_page("standard", 2, "Treatment of exceptional designs is considered separately.")
    tools.bank.source_manifest["standard"] = "standard-v1"
    tools.bank.source_sections["standard:incorporated"] = {
        "document_id": "standard", "source_sha": "standard-v1", "reference": "Technical standard",
        "policy_keys": ["L01"], "source_ids": ["standard:p1", "standard:p2"] if complete else ["standard:p1"],
        "visual_sources": [],
    }
    tools.bank.records.append(tools.bank.records[0].model_copy(update={
        "key": "G01", "reference": "Technical standard", "role": "reference",
        "document_id": "standard", "source_sha": "standard-v1", "source_ids": ["standard:p1", "standard:p2"],
        "clauses": [Citation(source_id="standard:p1", quote=standard)],
    }))
    result, _ = tools.inspect(["L01"], [], [])
    assert ("G01" in tools.opened_policy_keys) is complete
    summaries = {p["key"]: p for p in result["policies"]}
    if complete:
        assert tools.anchors[summaries["G01"]["clause_handles"][0]].quote == standard
    else:
        assert "G01" not in summaries


@pytest.mark.parametrize(
    "postcode,status",
    [("ZZ29 6EP", "recognized_no_constraints"), ("QQ12 3XY", "postcode_not_found")],
)
def test_lookup_distinguishes_recognized_and_unknown_postcodes(tmp_path, postcode, status):
    """Only the opened site field supports a case-scoped, citable fixture lookup."""
    tools = investigator(tmp_path)
    store = tools.store
    store.put_document("form", "case", "case-001", "application_form.pdf", "v1", 2)
    store.put_page("form", 1, f"Application Form\nSITE Example Road, {postcode}\n")
    store.put_page("form", 2, "Agent contact details\nPostcode: ZZ25 1WD\n")
    tools.case.source_manifest["form"] = "v1"
    handle = first_handle(tools, "form:p1")
    agent_handle = first_handle(tools, "form:p2")

    def lookup(value, source):
        result, images = tools.dispatch(
            "lookup_site_constraints", {"postcode": value, "source_handle": source}
        )
        assert not images
        return result

    assert "error" in lookup("ZZ25 1WD", handle)
    assert "error" in lookup("ZZ25 1WD", agent_handle)
    assert "error" in lookup(postcode, "another-run-handle")
    result = lookup(postcode, handle)
    assert result["status"] == status
    assert (result["constraints"] is None) == (status == "postcode_not_found")
    assert lookup(postcode.lower(), handle) == result
    span = result["source_spans"][0]
    assert store.check_citation(tools.anchors[span["handle"]], "case-001") == "valid"
    assert store.check_citation(tools.anchors[span["handle"]], "case-002") == "outside_scope"
