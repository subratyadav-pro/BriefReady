import pytest

from app.config.categories import Category
from app.engine.evidence_validator import EvidenceValidationError
from app.engine.input_processor import prepare_clarification, prepare_original
from app.engine.requirement_classifier import classify_candidate, classify_missing_decision
from app.schemas.analysis import Clarification, Origin, RequirementStatus, ReviewStatus
from app.schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate


def candidate(source, statement, *, quote=None, category=Category.FUNCTIONAL_FEATURES, **changes):
    return RequirementCandidate(**({
        "category": category,
        "statement": statement,
        "basis": CandidateBasis.EXPLICIT,
        "evidence": [CandidateQuote(source_id=source.source_id, quote=quote or statement)],
        "ambiguity": None,
        "potential_conflict": None,
    } | changes))


def classify(item, *sources, **options):
    return classify_candidate(item, sources, requirement_id="decision-1", **options)


def linked_answer(source, requirement_id="decision-1"):
    return Clarification(
        id=source.source_id, source_id=source.source_id,
        requirement_id=requirement_id, answer=source.text,
    )


def test_explicit_specific_requirement_is_confirmed_with_offsets():
    source = prepare_original("💳\r\n  Export orders as CSV.\n")
    result = classify(candidate(source, "Export orders as CSV."), source)
    assert result.status == RequirementStatus.CONFIRMED
    assert result.origin == Origin.EXTRACTED
    assert result.evidence[0].start == 5
    assert source.text[result.evidence[0].start:result.evidence[0].end] == "Export orders as CSV."
    assert source.text == "💳\r\n  Export orders as CSV.\n"


@pytest.mark.parametrize(("statement", "quote"), [
    ("Export orders as CSV.", "Send invoices by email."),
    ("Support online payments.", "support online payments"),
    ("Support online payments.", "Support online payments"),
])
def test_textual_match_does_not_establish_unrelated_or_qualified_requirement(statement, quote):
    context = {
        "Send invoices by email.": "Send invoices by email.",
        "support online payments": "Do not support online payments.",
        "Support online payments": "Support online payments only if approved.",
    }[quote]
    source = prepare_original(context)
    result = classify(candidate(source, statement, quote=quote), source)
    assert result.status == RequirementStatus.UNCLEAR
    assert result.evidence
    assert "does not directly establish" in result.reason


def test_fabricated_evidence_is_rejected():
    source = prepare_original("Build a dashboard.")
    with pytest.raises(EvidenceValidationError, match="verbatim"):
        classify(candidate(source, "Export orders as CSV."), source)


@pytest.mark.parametrize(("text", "category"), [
    ("Make the dashboard modern.", Category.DESIGN_UX),
    ("Integrate online payments. Provider unspecified.", Category.CONSTRAINTS_INTEGRATIONS),
    ("Deliver ASAP.", Category.TIMELINE),
    ("Deliver by 01/02/2027.", Category.TIMELINE),
    ("Deliver by February 30, 2027.", Category.TIMELINE),
    ("Deliver by 15 January.", Category.TIMELINE),
    ("Budget is 5k.", Category.BUDGET),
    ("Budget is around USD 5,000.", Category.BUDGET),
    ("Budget is USD 500-900.", Category.BUDGET),
])
def test_vague_incomplete_or_ambiguous_requirements_are_unclear(text, category):
    source = prepare_original(text)
    assert classify(candidate(source, text, category=category), source).status == RequirementStatus.UNCLEAR


@pytest.mark.parametrize(("text", "category"), [
    ("Deliver by 15 January 2027.", Category.TIMELINE),
    ("Deliver by 2027-01-15.", Category.TIMELINE),
    ("The budget is INR 5,000.", Category.BUDGET),
    ("The budget is \u20b95,000.", Category.BUDGET),
])
def test_explicit_valid_deadline_or_budget_can_be_confirmed(text, category):
    source = prepare_original(text)
    assert classify(candidate(source, text, category=category), source).status == RequirementStatus.CONFIRMED


def test_same_source_conflicting_deadline_without_model_warning():
    source = prepare_original("Deliver by January 15, 2027. Deliver by January 22, 2027.")
    item = candidate(source, "Deliver by January 15, 2027.", category=Category.TIMELINE)
    result = classify(item, source)
    assert result.status == RequirementStatus.UNCLEAR
    assert "contradiction" in result.reason


def test_clarification_answer_conflict_and_explicit_correction():
    first = prepare_original("Deliver by January 15, 2027.")
    second = prepare_clarification("January 22, 2027.")
    item = candidate(first, first.text, category=Category.TIMELINE)
    unrelated = classify(item, first, second, clarifications=[linked_answer(second, "another-decision")])
    assert unrelated.status == RequirementStatus.CONFIRMED
    contested = classify(item, first, second, clarifications=[linked_answer(second)])
    assert contested.status == RequirementStatus.UNCLEAR

    correction = prepare_clarification("Correction: deliver by January 29, 2027.")
    corrected = candidate(
        correction, "deliver by January 29, 2027.", category=Category.TIMELINE,
        evidence=[*item.evidence, CandidateQuote(source_id=correction.source_id, quote=correction.text)],
        potential_conflict="The earlier deadline differs.",
    )
    result = classify(corrected, first, second, correction, clarifications=[
        linked_answer(second), linked_answer(correction),
    ])
    assert result.status == RequirementStatus.CONFIRMED
    assert [span.source_id for span in result.evidence] == [first.source_id, correction.source_id]
    assert first.text == "Deliver by January 15, 2027."

    later = prepare_clarification("February 1, 2027.")
    result = classify(corrected, first, second, correction, later, clarifications=[
        linked_answer(second), linked_answer(correction), linked_answer(later),
    ])
    assert result.status == RequirementStatus.UNCLEAR


def test_conflicting_budget_answers_are_unclear():
    original = prepare_original("The budget is USD 5,000.")
    answer = prepare_clarification("USD 7,000.")
    item = candidate(original, original.text, category=Category.BUDGET)
    result = classify(item, original, answer, clarifications=[linked_answer(answer)])
    assert result.status == RequirementStatus.UNCLEAR
    assert "contradiction" in result.reason


def test_conflicting_positive_and_negative_requirements():
    original = prepare_original("Support online payments.")
    answer = prepare_clarification("Do not support online payments.")
    result = classify(candidate(original, original.text), original, answer)
    assert result.status == RequirementStatus.UNCLEAR
    assert "opposite requirement" in result.reason


def test_model_flags_are_provisional_and_prevent_overconfidence():
    source = prepare_original("Export orders as CSV.")
    item = candidate(source, source.text, ambiguity="Export format may need review.")
    result = classify(item, source, review_status=ReviewStatus.VERIFIED)
    assert result.status == RequirementStatus.UNCLEAR
    assert result.review_status == ReviewStatus.VERIFIED
    assert "possible ambiguity" in result.reason


@pytest.mark.parametrize("cited", [False, True])
def test_inferred_candidate_remains_unclear_even_if_reviewed(cited):
    source = prepare_original("Build a store with online payments.")
    item = candidate(source, "Integrate Stripe.", basis=CandidateBasis.INFERRED,
                     evidence=[CandidateQuote(source_id=source.source_id, quote=source.text)] if cited else [])
    result = classify(item, source, review_status=ReviewStatus.EDITED)
    assert result.status == RequirementStatus.UNCLEAR
    assert result.review_status == ReviewStatus.EDITED


def test_applicable_missing_decision_has_no_evidence():
    result = classify_missing_decision(
        requirement_id="provider", category=Category.CONSTRAINTS_INTEGRATIONS,
        decision="Choose a payment provider.", reason="Online payments are required and no provider was named.",
        critical=True, review_status=ReviewStatus.VERIFIED,
    )
    assert result.status == RequirementStatus.MISSING
    assert result.evidence == []
    assert result.origin == Origin.GAP
    assert result.critical
    assert result.review_status == ReviewStatus.VERIFIED

def test_different_linked_non_numeric_answers_stay_unclear():
    first = prepare_clarification("Use Stripe.")
    second = prepare_clarification("Use PayPal.")
    item = candidate(first, first.text, category=Category.CONSTRAINTS_INTEGRATIONS)
    result = classify(item, first, second, clarifications=[linked_answer(first), linked_answer(second)])
    assert result.status == RequirementStatus.UNCLEAR
    assert "need reconciliation" in result.reason
