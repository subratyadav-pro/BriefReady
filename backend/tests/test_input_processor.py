import pytest
from pydantic import ValidationError

from app.engine.input_processor import prepare_clarification, prepare_original
from app.schemas.analysis import SourceKind
from app.schemas.requests import AnalyzeRequest


def test_original_text_is_preserved(sample_requests):
    text = sample_requests["commerce"]
    request = AnalyzeRequest(request_text=text)
    source = prepare_original(request.request_text)
    assert source.text == text
    assert source.kind == SourceKind.ORIGINAL
    with pytest.raises(ValidationError, match="frozen"):
        source.text = "changed"


@pytest.mark.parametrize("text", ["", " \t\r\n ", "a" * 10_001, 42])
def test_invalid_original_text(text):
    with pytest.raises(ValidationError):
        AnalyzeRequest(request_text=text)
    with pytest.raises(ValidationError):
        prepare_original(text)


def test_limits_use_unicode_code_points():
    assert len(prepare_original("💳" * 10_000).text) == 10_000
    assert len(prepare_clarification("💳" * 2_000).text) == 2_000
    with pytest.raises(ValidationError, match="answer limit"):
        prepare_clarification("💳" * 2_001)


def test_clarification_creates_separate_source():
    original = prepare_original("Please build a site.\n")
    answer = prepare_clarification("  Launch on 15 January.\r\n")
    assert answer.source_id != original.source_id
    assert answer.kind == SourceKind.CLARIFICATION
    assert answer.text == "  Launch on 15 January.\r\n"
    assert original.text == "Please build a site.\n"
