import json

import pytest

from app.config.categories import Category
from app.engine.clarification_question_generator import generate_clarification_questions
from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.engine.readiness_calculator import calculate_readiness
from app.engine.requirement_extractor import parse_candidates
from app.services.indexed_extraction import CATEGORIES, IndexedInput
from app.schemas.extraction import CandidateQuote, RequirementCandidate


@pytest.mark.parametrize("mode", ["regular", "indexed"])
@pytest.mark.parametrize(("category", "quotes", "expected"), [
    (Category.TIMELINE, ["Client records must be supplied by 5 April 2027.",
                         "Final delivery deadline: 20 April 2027."], ["confirmed", "confirmed"]),
    (Category.TIMELINE, ["Client records must be supplied by 5 April 2027.",
                         "Client records must be supplied by 7 April 2027.",
                         "Final delivery deadline: 20 April 2027."], ["unclear", "unclear", "confirmed"]),
    (Category.TIMELINE, ["Deploy by 2027-08-19 if the network is approved.",
                         "Deliver by 2027-08-22."], ["unclear", "confirmed"]),
    (Category.TIMELINE, ["Final delivery deadline: 15 August 2027.",
                         "Final deployment deadline: 20 August 2027."], ["confirmed", "confirmed"]),
    (Category.BUDGET, ["The total development budget is USD 9500.", "The hosting budget is USD 700.",
                       "USD 1400 after acceptance."], ["confirmed", "confirmed", "confirmed"]),
    (Category.CONSTRAINTS_INTEGRATIONS, ["Identity provider: Okta.", "Identity provider: Auth0.",
                                        "Storage provider: Wasabi."], ["unclear", "unclear", "confirmed"]),
])
def test_exact_scope_from_both_extraction_representations(mode, category, quotes, expected):
    text = "\n".join(quotes)
    if mode == "indexed":
        text += "\n" + "\n".join(f"Background archive record {n}." for n in range(25))
    source = prepare_original(text)
    if mode == "indexed":
        indexed = IndexedInput.prepare(json.dumps({"sources": [source.model_dump(mode="json")]}))
        raw = indexed.expand(json.dumps(dict(
            facts=[dict(c=CATEGORIES.index(category), r=list(range(1, len(quotes) + 1)))],
            open=[], conflicts=[], context=list(range(len(quotes) + 1, len(quotes) + 26)),
        )))
    else:
        raw = json.dumps({"candidates": [dict(category=category, basis="explicit", statement=quote, ambiguity=None,
                                              potential_conflict=None, evidence=[dict(source_id=source.source_id, quote=quote)])
                                         for quote in quotes]})
    parsed = parse_candidates(raw, {source.source_id: text}, sources=[source])
    decisions = analyse_missing_decisions(parsed.candidates, [source])
    for quote, status in zip(quotes, expected, strict=True):
        item, = [row for row in decisions.requirements if row.category == category
                 and any(span.quote == quote for span in row.evidence)]
        assert item.status == status
        assert all(text[span.start:span.end] == span.quote for span in item.evidence)
    if expected[:2] == ["unclear", "unclear"]:
        questions = generate_clarification_questions(decisions.requirements, sources=[source])
        match, = [q for q in questions if q.conflict_evidence]
        assert {span.quote for span in match.conflict_evidence} == set(quotes[:2])
        assert not next(row for row in calculate_readiness(decisions).categories if row.category == category).resolved


def test_model_grouping_does_not_turn_different_verified_obligations_into_a_conflict():
    handoff = "The supplier must send records by 6 May 2027."
    delivery = "Final delivery deadline: 29 May 2027."
    source = prepare_original(f"{handoff}\n{delivery}")
    candidate = RequirementCandidate(category=Category.TIMELINE, basis="explicit", statement=handoff,
                                     ambiguity=None, potential_conflict="Two dates differ.",
                                     evidence=[CandidateQuote(source_id=source.source_id, quote=quote)
                                               for quote in (handoff, delivery)])
    decisions = analyse_missing_decisions([candidate], [source])
    schedule = [row for row in decisions.requirements if row.category == Category.TIMELINE]
    assert len(schedule) == 2 and all(row.status == "confirmed" for row in schedule)
    assert {tuple(e.quote for e in row.evidence) for row in schedule} == {(handoff,), (delivery,)}


def test_integration_identity_is_stable_when_an_unrelated_role_is_added():
    original = "Storage provider: Wasabi."
    def analyze(quotes):
        source = prepare_original("\n".join(quotes))
        candidates = [RequirementCandidate(category=Category.CONSTRAINTS_INTEGRATIONS, basis="explicit",
                                           statement=quote, ambiguity=None, potential_conflict=None,
                                           evidence=[CandidateQuote(source_id=source.source_id, quote=quote)])
                      for quote in quotes]
        analysis = analyse_missing_decisions(candidates, [source])
        return next(item for item in analysis.requirements if item.requirement == original)

    first = analyze([original])
    second = analyze([original, "Email provider: Postmark."])
    assert first.id == second.id and first.status == second.status == "confirmed"
