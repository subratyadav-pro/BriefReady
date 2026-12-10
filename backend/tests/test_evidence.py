import pytest
from pydantic import ValidationError

from app.schemas.analysis import Analysis, Evidence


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
