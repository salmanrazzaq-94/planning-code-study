"""Reconstruct the canonical catalogue from the admitted policy originals."""

import re
from pathlib import Path
from typing import Any

from planning.corpus import registered_sources
from planning.knowledge import PolicyKnowledge, PolicyRecord
from planning.models import Citation
from planning.store import Store, digest

LOCAL_HEADING = re.compile(r"(?m)^[ \t]*Policy[ \t]+(\d{1,2}):[ \t]*([^\n]+)")
APPENDIX_HEADING = re.compile(r"\s*Appendix\s+(\d+)\s*:")
NATIONAL_HEADING = re.compile(r"\s*(\d+)\.[ \t]+([A-Z][^\n]+)")
REFERENCE_BRIEF = (
    "Supporting guidance, area context or statutory framework; consult original material "
    "for applicable details and decision duties, not a separate blanket applicant checklist."
)


def _local_plan(
    doc: dict[str, Any], pages: list[dict[str, Any]]
) -> tuple[list[PolicyRecord], dict[str, dict[str, Any]]]:
    """Read headings using the layout of the supplied adopted Doncaster plan."""
    headings = [
        (i, m)
        for i, page in enumerate(pages)
        if 20 <= page["page"] <= 251
        for m in LOCAL_HEADING.finditer(page["text"])
        if ".." not in m[0] and not m[2].strip().endswith(").")
    ]
    if [int(m[1]) for _, m in headings] != list(range(1, 74)):
        raise ValueError("Cannot establish all 73 operative headings in the supplied Local Plan layout")
    records = []
    for j, (start, match) in enumerate(headings):
        end, boundary = headings[j + 1] if j + 1 < len(headings) else (251, None)
        number = int(match[1])
        reference = f"Policy {number}"
        title = f"{reference}: {match[2].strip()}"
        window = pages[start:end + 1]
        clauses = []
        for i, page in enumerate(window, start):
            first = match.start() if i == start else 0
            last = boundary.start() if i == end and boundary is not None else len(page["text"])
            if quote := page["text"][first:last].strip():
                clauses.append(Citation(source_id=page["source_id"], quote=quote))
        records.append(
            PolicyRecord(
                key=f"L{number:02d}", policy_id=doc["id"] + ":" + digest("policy" + reference)[:12],
                document_id=doc["id"], source_sha=doc["sha"], reference=reference,
                title=title, role="policy", brief=title, clauses=clauses,
                source_ids=sorted(p["source_id"] for p in window),
            )
        )

    appendices = [(i, m[1]) for i, page in enumerate(pages) if page["page"] > 252 and (m := APPENDIX_HEADING.match(page["text"]))]
    if sorted(int(n) for _, n in appendices) != list(range(1, 13)):
        raise ValueError("Cannot establish all 12 appendices in the supplied Local Plan layout")
    sections = {
        doc["id"] + ":appendix:" + number: {
            "document_id": doc["id"], "source_sha": doc["sha"], "reference": "Appendix " + number,
            "source_ids": [
                p["source_id"] for p in pages[start:(appendices[j + 1][0] if j + 1 < len(appendices) else len(pages))]
            ],
        }
        for j, (start, number) in enumerate(appendices)
    }
    return records, sections


def _national_framework(doc: dict[str, Any], pages: list[dict[str, Any]]) -> list[PolicyRecord]:
    """Identify the continuous chapter sequence before the first annex."""
    headings: list[tuple[int, str]] = []
    annex = len(pages)
    for i, page in enumerate(pages[3:], 3):
        if re.match(r"\s*Annex\s+1\b", page["text"]):
            annex = i
            break
        match = NATIONAL_HEADING.match(page["text"])
        if match and int(match[1]) == len(headings) + 1:
            headings.append((i, match[2].strip()))
    if len(headings) != 17:
        raise ValueError("Cannot establish all 17 chapters in the supplied NPPF layout")
    records = []
    for i, (start, title) in enumerate(headings):
        number = i + 1
        end = headings[number][0] if number < len(headings) else annex
        window = pages[start:end]
        records.append(
            PolicyRecord(
                key=f"N{number:02d}", policy_id=doc["id"] + f":chapter:{number}",
                document_id=doc["id"], source_sha=doc["sha"], reference=f"NPPF chapter {number}",
                title=title, role="framework" if number == 3 else "policy",
                brief=" ".join(window[0]["text"].splitlines()[2:8]),
                clauses=[Citation(source_id=p["source_id"], quote=p["text"]) for p in window if p["text"].strip()],
                source_ids=[p["source_id"] for p in window],
            )
        )
    return records


def rebuild_catalogue(root: Path, store: Store) -> PolicyKnowledge:
    """Build original-source identities and page windows without reading the shipped seed."""
    documents = store.documents(kind="policy")
    local = [d for d in documents if Path(d["path"]).name.startswith("Doncaster_Local_Plan_Adopted_")]
    national = [d for d in documents if Path(d["path"]).name.startswith("National_Planning_Policy_Framework_")]
    if len(local) != 1 or len(national) != 1:
        raise ValueError("Expected one adopted Doncaster Local Plan and one supplied national framework")
    records, sections = _local_plan(local[0], store.document_pages(local[0]["id"]))
    records.extend(_national_framework(national[0], store.document_pages(national[0]["id"])))
    primary = {local[0]["id"], national[0]["id"]}
    registered = {entry["resolved_path"]: entry for entry in registered_sources(root)}
    for number, doc in enumerate((d for d in documents if d["id"] not in primary), 1):
        pages = store.document_pages(doc["id"])
        first = next((p for p in pages if p["text"].strip()), None)
        source_ids = [p["source_id"] for p in pages]
        name = Path(doc["path"]).stem
        records.append(
            PolicyRecord(
                key=f"G{number:02d}", policy_id=doc["id"] + ":reference",
                document_id=doc["id"], source_sha=doc["sha"], reference=name,
                title=name, role="reference", brief=REFERENCE_BRIEF,
                clauses=[Citation(source_id=first["source_id"], quote=first["text"])] if first else [],
                source_ids=source_ids,
            )
        )
        entry = registered.get(doc["path"])
        if not entry or not entry.get("incorporated_by"):
            continue
        if (
            set(entry["incorporated_by"]) - {p.key for p in records}
            or any(store.check_citation(Citation.model_validate(c), "") != "valid" for c in entry["incorporation_citations"])
            or any(not 1 <= page <= len(pages) for page in entry.get("visual_pages", []))
        ):
            raise ValueError("Incorporating clause or referenced standard changed; review its sources")
        sections[doc["id"] + ":incorporated-reference"] = {
            "document_id": doc["id"], "source_sha": doc["sha"], "reference": entry["title"],
            "policy_keys": entry["incorporated_by"], "source_ids": source_ids,
            "visual_sources": [pages[n - 1]["source_id"] for n in entry.get("visual_pages", [])],
        }
    return PolicyKnowledge(
        source_manifest={d["id"]: d["sha"] for d in documents},
        records=sorted(records, key=lambda record: record.key),
        source_sections=sections,
        fact_definitions={},
        lineage={"catalogue_builder": "original-policy-sources-v1"},
    )
