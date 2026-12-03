"""Source references select immutable source text rather than generating quotations."""

import pytest

from planning.models import Citation
from planning.sources import materialise_references, source_spans


def test_display_compacts_pdf_padding_without_changing_original_citations():
    """Whitespace padding must not inflate every model call or alter source words."""
    text = "GIA" + " " * 2000 + "150 m2\nHeight" + " " * 2000 + "2.4 m\n"
    anchors, book = source_spans(
        [{"source_id": "p:p1", "text": text}], set(), max_chars=10000
    )
    assert len(book) < 200
    assert "GIA\t150 m2\nHeight\t2.4 m" in book
    assert next(iter(anchors.values())).quote == text


def test_every_character_is_retained_and_selected_quote_is_supplied_by_code():
    """Source chunking cannot discard a qualification or fabricate a quotation."""
    text = "New non-residential development\n\nScale commensurate with an existing use,\nor reasonably required for a new use.\n"
    spans, book = source_spans(
        [{"source_id": "p:p1", "text": text}], set(), max_chars=45
    )
    assert "".join(c.quote for c in spans.values()) == text
    key = next(k for k, c in spans.items() if "reasonably" in c.quote)
    cite = Citation(source_id=key, quote="")
    materialise_references([cite], spans)
    assert cite.source_id == "p:p1"
    assert cite.quote == "or reasonably required for a new use.\n"
    assert key in book


def test_model_cannot_attach_a_different_quote_to_a_valid_span_or_use_unknown_id():
    """A valid source label is not authority for invented text."""
    spans, _ = source_spans(
        [{"source_id": "p:p1", "text": "The actual clause."}], set()
    )
    with pytest.raises(ValueError, match="quote"):
        materialise_references(
            [Citation(source_id="T0001", quote="An invented obligation")], spans
        )
    with pytest.raises(ValueError, match="Unknown"):
        materialise_references([Citation(source_id="T9999", quote="")], spans)


def test_visual_reference_cannot_be_used_as_a_textual_quote():
    """The source modality must remain explicit when text is only a diagram description."""
    spans, _ = source_spans([{"source_id": "p:p1", "text": ""}], {"p:p1"})
    with pytest.raises(ValueError, match="modality"):
        materialise_references(
            [Citation(source_id="V0001", quote="minimum21m", visual=False)], spans
        )
    cite = Citation(
        source_id="V0001", quote="Written21m annotation in diagram", visual=True
    )
    materialise_references([cite], spans)
    assert cite.source_id == "p:p1" and cite.visual
