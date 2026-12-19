import asyncio
import json

import httpx
import pytest

from app.config.categories import Category
from app.config.settings import Settings
from app.engine.ambiguity_detector import assess_ambiguity
from app.engine.input_processor import prepare_original
from app.engine.requirement_extractor import extract_requirements, parse_candidates
from app.engine.evidence_validator import EvidenceValidationError, validate_evidence
from app.api.request_limits import BudgetedProvider, RequestLimits, RequestThrottled
from app.schemas.extraction import CandidateQuote, RequirementCandidate
from app.services.indexed_extraction import IndexedInput
from app.services.llm_provider import GeminiProvider, InvalidProviderOutput


def indexed(source):
    return IndexedInput.prepare(json.dumps({"sources": [source.model_dump(mode="json")]}))


def wire(refs, *, context=(), conflicts=()):
    return json.dumps({"facts": [{"c": 2, "r": refs}] if refs else [], "open": [],
                       "conflicts": [{"c": 2, "r": group} for group in conflicts], "context": list(context)})


def dense_lines(number):
    return [f"Staff must export report number {index}." for index in range(number)]


@pytest.mark.parametrize(("text", "use_index"), [
    ("Write a handover note.", False),
    ("🚲" * 9900, False),
    (" ".join(dense_lines(28)), True),
    ("\n".join(dense_lines(160)), True),
])
def test_the_strategy_uses_passage_density_not_total_length(text, use_index):
    assert (indexed(prepare_original(text)) is not None) == use_index


def test_repeated_unicode_quotation_resolves_to_the_selected_occurrence():
    quote = "Staff must export reports for München 🚲."
    text = "## First\r\n- " + quote + "\r\n" + "\r\n".join(dense_lines(25)) + "\r\n## Second\r\n- " + quote
    source = prepare_original(text)
    prepared = indexed(source)
    wanted = max(prepared.passages)
    result = parse_candidates(prepared.expand(wire([wanted])), {source.source_id: text}, sources=[source])
    span, = validate_evidence(result.candidates[0].evidence, {source.source_id: source})
    assert span.start == text.rindex(quote)
    assert text[span.start:span.end] == span.quote
    assert result._coverage_limited


def test_incorrect_indexed_evidence_offset_is_rejected():
    source = prepare_original("🚲 Staff must export reports.")
    quote = CandidateQuote(source_id=source.source_id, quote="Staff must export reports.")
    quote._span = (1, len(source.text))
    with pytest.raises(EvidenceValidationError, match="source range"):
        validate_evidence([quote], {source.source_id: source})


def test_failed_provider_attempt_also_consumes_the_operation_budget():
    calls = []

    class FailingProvider:
        async def complete(self, **kwargs):
            calls.append(kwargs)
            raise InvalidProviderOutput("Synthetic failure.")

    async def run():
        settings = Settings(_env_file=None, llm_max_attempts=1)
        provider = BudgetedProvider(settings, RequestLimits(), FailingProvider())
        request = {"instructions": "Extract", "source_data": "{}", "schema": {}, "timeout_seconds": 1.0}
        with pytest.raises(InvalidProviderOutput):
            await provider.complete(**request)
        with pytest.raises(RequestThrottled, match="analysis request limit"):
            await provider.complete(**request)

    asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize("reply", [
    wire([900]), wire([1, 1]), wire([1], context=[1]), wire([], conflicts=[[1]]),
    wire([], context=[999]), '{"facts": [',
])
def test_indexed_output_rejects_invalid_reference_protocol(reply):
    prepared = indexed(prepare_original("\n".join(dense_lines(30))))
    with pytest.raises((ValueError, KeyError)):
        prepared.expand(reply)


def test_only_verified_background_may_be_excluded_from_coverage():
    source = prepare_original("\n".join([*dense_lines(27), "Background: the archive has older paper files.",
                                        "- Staff must edit exported reports."]))
    prepared = indexed(source)
    assert not prepared.expand(wire([*range(1, 28), 29], context=[28])).coverage_limited
    assert prepared.expand(wire(list(range(1, 28)), context=[28, 29])).coverage_limited


@pytest.mark.parametrize(("omitted", "partial"), [
    ("Fixed development budget: INR 25,000.", False),
    ("Fixed development budget: INR 25,000; Frontend framework: React.", False),
    ("Staff must make the opening day a success.", True),
])
def test_indexed_coverage_can_be_reconciled_only_by_a_confirmed_full_passage(omitted, partial):
    from app.engine.clarification_history import ClarificationHistory
    from app.services.analysis_service import COVERAGE_WARNING, build_analysis

    source = prepare_original("\n".join([*dense_lines(24), omitted]))

    class SparseProvider:
        async def complete(self, **kwargs):
            return indexed(source).expand(wire(list(range(1, 25))))

    result = asyncio.run(build_analysis(
        ClarificationHistory((source,)), settings=Settings(_env_file=None), provider=SparseProvider(),
    ))
    assert (COVERAGE_WARNING in result.warnings) is partial
    if not partial:
        item = next(row for row in result.requirements if row.id == "decision:budget")
        assert item.status == "confirmed"
        assert item.evidence[0].quote == omitted.split(";")[0]


def test_opposing_verified_passages_across_sections_keep_both_evidence_spans():
    source = prepare_original("Operators must export reports.\n\n## Later instructions\n"
                              "Operators must not export reports.\n" + "\n".join(dense_lines(24)))
    prepared = indexed(source)
    result = parse_candidates(prepared.expand(wire(list(range(3, 27)), conflicts=[[1, 2]])),
                              {source.source_id: source.text}, sources=[source])
    conflict = next(item for item in result.candidates if item.potential_conflict)
    assert not result._coverage_limited
    assert [e.quote for e in conflict.evidence] == ["Operators must export reports.", "Operators must not export reports."]


@pytest.mark.parametrize(("finish", "expected_stage"), [("MAX_TOKENS", "output_limit"), ("STOP", "references")])
def test_indexed_truncation_or_malformed_output_never_retries(finish, expected_stage):
    source = prepare_original("\n".join(dense_lines(30)))
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="synthetic", llm_max_attempts=2)
    calls = []

    def upstream(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"candidates": [{"finishReason": finish,
                                                          "content": {"parts": [{"text": "{bad JSON"}]}}]})

    adapter = GeminiProvider(settings, transport=httpx.MockTransport(upstream))
    with pytest.raises(InvalidProviderOutput) as error:
        asyncio.run(extract_requirements([source], settings=settings, provider=adapter))
    assert error.value.stage == expected_stage
    request, = calls
    assert request["generationConfig"]["maxOutputTokens"] == 4096
    assert "facts" in request["generationConfig"]["responseJsonSchema"]["properties"]


@pytest.mark.parametrize(("category", "primary", "other"), [
    (Category.TIMELINE, "Final delivery deadline: 10 February 2027.", "Design approval deadline: 10 January 2027."),
    (Category.BUDGET, "The total budget is USD 6000.", "USD 2000 after final acceptance."),
])
def test_interim_terms_do_not_conflict_with_primary_values(category, primary, other):
    source = prepare_original(primary + "\n" + other)
    sources = {source.source_id: source}
    for quote in (primary, other):
        item = RequirementCandidate(category=category, statement=quote, basis="explicit", ambiguity=None,
                                    potential_conflict=None, evidence=[CandidateQuote(source_id=source.source_id, quote=quote)])
        assert not assess_ambiguity(item, validate_evidence(item.evidence, sources), sources).issues
