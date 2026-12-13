import pytest
from pydantic import ValidationError

from app.engine.evidence_validator import EvidenceValidationError, index_sources, validate_evidence
from app.engine.input_processor import prepare_clarification, prepare_original
from app.schemas.analysis import Analysis, Evidence
from app.schemas.extraction import CandidateQuote


def test_evidence_offsets_use_unicode_code_points(analysis_payload, sample_requests):
    analysis = Analysis.model_validate(analysis_payload)
    span = analysis.requirements[0].evidence[0]
    source = sample_requests["commerce"]
    assert source[span.start:span.end] == span.quote
    assert len(source[:span.start].encode("utf-16-le")) // 2 == span.start + 1


@pytest.mark.parametrize("changes", [
    {"start": -1}, {"end": 0}, {"quote": "forged payment"},
    {"source_id": "unknown-source"},
])
def test_rejects_invalid_span_or_reference(analysis_payload, changes):
    analysis_payload["requirements"][0]["evidence"][0].update(changes)
    with pytest.raises(ValidationError):
        Analysis.model_validate(analysis_payload)


@pytest.mark.parametrize("field", ["start", "end"])
def test_exact_evidence_requires_both_offsets(analysis_payload, field):
    del analysis_payload["requirements"][0]["evidence"][0][field]
    with pytest.raises(ValidationError):
        Analysis.model_validate(analysis_payload)


def test_repeated_quote_can_point_to_second_occurrence(sample_requests):
    text = sample_requests["unicode-repeated-quote"]
    start = text.rindex("Stripe")
    span = Evidence(source_id="original", quote="Stripe", start=start, end=start + 6)
    assert span.start > text.index(span.quote)
    assert text[span.start:span.end] == span.quote


def test_confirmed_requires_evidence(analysis_payload):
    analysis_payload["requirements"][0]["evidence"] = []
    with pytest.raises(ValidationError, match="Confirmed requirements need evidence"):
        Analysis.model_validate(analysis_payload)


def test_missing_has_empty_evidence(analysis_payload):
    analysis_payload["requirements"][0]["status"] = "missing"
    with pytest.raises(ValidationError, match="empty evidence list"):
        Analysis.model_validate(analysis_payload)

def test_engine_returns_all_repeated_unicode_multiline_matches():
    quote = "First line\r\nSecond line"
    original_text = "\U0001f4b3 " + quote + " | " + quote
    source = prepare_original(original_text)
    item = CandidateQuote(source_id=source.source_id, quote=quote)
    spans = validate_evidence([item, item], index_sources([source]))
    assert [span.start for span in spans] == [2, 2 + len(quote) + 3]
    assert all(source.text[span.start:span.end] == quote for span in spans)
    assert source.text == original_text


@pytest.mark.parametrize("quote", ["Export orders", "Ship tomorrow"])
def test_engine_rejects_fabrication_even_if_other_source_contains_quote(quote):
    original = prepare_original("Create a dashboard.")
    clarification = prepare_clarification("Export orders")
    with pytest.raises(EvidenceValidationError, match="verbatim"):
        validate_evidence(
            [CandidateQuote(source_id=original.source_id, quote=quote)],
            index_sources([original, clarification]),
        )


def test_engine_rejects_unknown_source():
    with pytest.raises(EvidenceValidationError, match="unknown source"):
        validate_evidence(
            [CandidateQuote(source_id="unknown", quote="Create a dashboard.")],
            index_sources([prepare_original("Create a dashboard.")]),
        )
