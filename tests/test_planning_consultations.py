"""The investigation tool supplies complete original consultation advice."""

import hashlib
from pathlib import Path

import pymupdf
import pytest

from planning.investigation import SourceInvestigationTools
from planning.knowledge import PolicyKnowledge, case_knowledge
from planning.store import Store, normalise


@pytest.mark.parametrize(
    "filename,qualifications",
    [
        ("consultation_reply_pollution_control.pdf", ("favourable planning permission", "CON 1 and CON 3")),
        ("consultation_reply_tree_officer.pdf", ("preferably not be left as a condition", "Prior to")),
    ],
)
def test_consultation_inspection_preserves_qualifications_and_conditions(
    tmp_path, filename, qualifications
):
    """Original advice passes to the SDK without substituting a summary."""
    root = Path(__file__).resolve().parents[1]
    path = root / "data/doncaster/applications/case-002" / filename
    with pymupdf.open(path) as pdf:
        text = pdf[0].get_text(sort=True)
    store = Store(tmp_path / "planning.sqlite3")
    store.put_document("consult", "case", "case-002", str(path), hashlib.sha256(path.read_bytes()).hexdigest(), 1)
    store.put_page("consult", 1, text)
    case = case_knowledge(store, "case-002")
    bank = PolicyKnowledge(source_manifest={}, records=[], fact_definitions={})
    sources = SourceInvestigationTools(store, case, bank, "fixture")
    result, images = sources.inspect([], ["consult:p1"], [])
    quotes = "".join(s["quote"] for s in result["source_spans"])
    assert quotes == text
    assert all(normalise(value) in normalise(quotes) for value in qualifications)
    assert not images
