import json

import pytest
from app.engine.missing_decision_analyser import _deduplicate_milestones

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


@pytest.mark.parametrize("other,expected", [
    ("Testing by 2 March 2027.", "confirmed"),
    ("Testing by 3 March 2027.", "unclear"),
    ("Migration by 2 March 2027.", "confirmed"),
])
def test_combined_milestone_schedule_removes_only_confirmed_exact_components(other, expected):
    schedule = "Development by 1 March 2027, testing by 2 March 2027, and final deployment by 4 March 2027."
    component = "testing by 2 March 2027"
    source = prepare_original(f"{schedule}\n{other}")
    candidates = [RequirementCandidate(
        category="timeline", basis="explicit", statement=quote, ambiguity=None, potential_conflict=None,
        evidence=[CandidateQuote(source_id=source.source_id, quote=quote)],
    ) for quote in (schedule, component, other)]
    result = analyse_missing_decisions(candidates, [source])
    combined = next(r for r in result.requirements if r.requirement == schedule)
    assert combined.status == expected
    assert all(source.text[e.start:e.end] == e.quote for r in result.requirements for e in r.evidence)
    if other.startswith("Migration"):
        assert any(r.requirement == other for r in result.requirements)
        assert not any(r.requirement == component for r in result.requirements)
        assert any(e.quote == component for e in combined.evidence)
    if expected == "unclear":
        assert any(r.status == "unclear" and any(e.quote == other for e in r.evidence)
                   for r in result.requirements)
    assert _deduplicate_milestones(list(result.requirements)) == list(result.requirements)


@pytest.mark.parametrize("technology,budget,delivery", [
    ("Frontend framework: Svelte.", "The approved project budget is INR 12000.", "Deliver by 20 August 2027."),
    ("Use Django for the backend.", "Project budget: EUR 4000.", "Deliver by 20 September 2027."),
])
def test_exact_cross_category_paragraph_retains_each_commitment(technology, budget, delivery):
    source = prepare_original(f"Reference: dispatch prototype.\n{technology} {budget} {delivery}")
    paragraph = f"{technology} {budget} {delivery}"
    candidate = RequirementCandidate(
        category=Category.OBJECTIVE_SCOPE, basis="explicit", statement=paragraph,
        ambiguity=None, potential_conflict=None, evidence=[CandidateQuote(source_id=source.source_id, quote=paragraph)],
    )
    result = analyse_missing_decisions([candidate], [source])
    expected = {technology: Category.CONSTRAINTS_INTEGRATIONS, budget: Category.BUDGET, delivery: Category.TIMELINE}
    for quote, category in expected.items():
        row, = [row for row in result.requirements if row.category == category
                and any(span.quote == quote for span in row.evidence)]
        assert row.status == "confirmed"
        assert all(source.text[span.start:span.end] == span.quote for span in row.evidence)


def test_explicit_scope_exclusion_does_not_create_a_payment_gap_and_preserves_opposition():
    exclusion = "Online payments are excluded from the project scope."
    for included in (False, True):
        positive = "Accept online payments."
        source = prepare_original(f"Build a reservations website. {exclusion}" + (f" {positive}" if included else ""))
        facts = [RequirementCandidate(category="functional_features", basis="explicit", statement=positive,
                                      ambiguity=None, potential_conflict=None,
                                      evidence=[CandidateQuote(source_id=source.source_id, quote=positive)])] if included else []
        result = analyse_missing_decisions(facts, [source])
        scope = next(row for row in result.requirements if row.id == "decision:scope")
        assert scope.scope_priority.value == "out_of_scope" and scope.evidence[0].quote == exclusion
        payment = next((row for row in result.requirements if row.id == "decision:payment_functionality"), None)
        if included:
            assert payment.status == "unclear"
            assert {span.quote for span in payment.evidence} == {positive, exclusion}
        else:
            assert payment is None and not any(row.id == "decision:payment_provider" for row in result.requirements)


@pytest.mark.parametrize("other,expected", [
    ("", "confirmed"),
    ("Testing must be completed by 28 January 2027.", "unclear"),
    ("Final delivery deadline: 24 January 2027.", "confirmed"),
])
def test_milestone_series_uses_its_explicit_obligations(other, expected):
    quote = "Development must be completed by 20 January 2027, testing by 27 January 2027, and final deployment by 31 January 2027."
    source = prepare_original(f"{quote}\n{other}".strip())
    raw = json.dumps({"candidates": [
        {"category": "timeline", "basis": "explicit", "statement": quote,
         "ambiguity": None, "potential_conflict": "Multiple dates differ.",
         "evidence": [{"source_id": source.source_id, "quote": quote}]},
    ]})
    parsed = parse_candidates(raw, {source.source_id: source.text}, sources=[source])
    assert not parsed._incomplete
    result = analyse_missing_decisions(parsed.candidates, [source])
    milestone, = [row for row in result.requirements if row.requirement == quote]
    assert milestone.status == expected
    assert milestone.evidence[0].quote == source.text[milestone.evidence[0].start:milestone.evidence[0].end]
    if not other:
        assert milestone.id == "decision:delivery_deadline"


def test_labelled_technologies_and_acceptance_facts_recover_cross_category_summary():
    authored = [
        ("The frontend must use Vue and Bootstrap CSS.", "design_ux"),
        ("The backend must use Django with Python 3.12.", "design_ux"),
        ("CSS framework: Bulma.", "design_ux"),
        ("Authentication must use JWT with role-based access control.", "design_ux"),
        ("The export must contain 50 audit records.", "acceptance_criteria"),
        ("A signed-in user must be able to download a report.", "acceptance_criteria"),
    ]
    text = "\n".join([*(quote for quote, _ in authored[:4]), "## 4. Acceptance criteria",
                       " ".join(quote for quote, _ in authored[4:])])
    source = prepare_original(text)
    candidates = [
        RequirementCandidate(category=category, basis="explicit", statement=quote, ambiguity=None, potential_conflict=None,
                             evidence=[CandidateQuote(source_id=source.source_id, quote=quote)])
        for quote, category in authored
    ]
    candidates.append(RequirementCandidate(
        category="acceptance_criteria", basis="explicit", statement="Acceptance criteria",
        ambiguity=None, potential_conflict=None,
        evidence=[CandidateQuote(source_id=source.source_id, quote=authored[4][0])],
    ))
    result = analyse_missing_decisions(candidates, [source])
    for quote, _ in authored[:4]:
        tech, = [row for row in result.requirements if row.requirement == quote]
        assert tech.status == "confirmed" and tech.category == Category.CONSTRAINTS_INTEGRATIONS
    acceptance = next(row for row in result.requirements if row.id == "decision:acceptance_criteria")
    assert acceptance.status == "confirmed"
    assert {span.quote for span in acceptance.evidence} == {quote for quote, _ in authored[4:]}
    assert not result.unsupported_candidates
    assert not any(q.requirement_id == acceptance.id for q in generate_clarification_questions(result.requirements))


@pytest.mark.parametrize("resolved,score", [(False, 78), (True, 100)])
def test_library_style_website_keeps_only_real_gaps_until_explicit_source_answers(resolved, score):
    authored = [
        ("The project objective is to track equipment loans.", "objective_scope"),
        ("The first release is limited to managing equipment loans.", "objective_scope"),
        ("Build an equipment loan website.", "deliverables"),
        ("Members must search equipment records.", "functional_features"),
        ("Show loan due dates to members.", "timeline"),
        ("The overdue fine is ₹5 per day.", "budget"),
        ("The website must have a responsive layout.", "design_ux"),
        ("Technology stack: React, Tailwind CSS, FastAPI, PostgreSQL, and JWT.", "design_ux"),
        ("Development must be completed by 20 January 2027, testing by 27 January 2027, and final deployment by 31 January 2027.", "timeline"),
        ("The total approved project budget is INR 15000, including testing and hosting.", "budget"),
        ("The operations lead handles final approval.", "responsibilities_content"),
        ("Acceptance criteria: process 20 test returns without errors.", "acceptance_criteria"),
    ]
    if resolved:
        authored.extend([
            ("Include Home, Catalogue and Loans pages.", "deliverables"),
            ("The client will provide all website text and photos.", "responsibilities_content"),
        ])
    source = prepare_original("\n".join(quote for quote, _ in authored))
    raw = json.dumps({"candidates": [
        {"statement": quote, "category": category, "basis": "explicit", "ambiguity": None,
         "potential_conflict": None, "evidence": [{"source_id": source.source_id, "quote": quote}]}
        for quote, category in authored
    ] + [{"statement": "Delivery deadline", "category": "timeline", "basis": "explicit",
          "ambiguity": "The candidate mixes delivery with application dates.", "potential_conflict": None,
          "evidence": [{"source_id": source.source_id, "quote": "Show loan due dates to members."}]}]})
    parsed = parse_candidates(raw, {source.source_id: source.text}, sources=[source])
    result = analyse_missing_decisions(parsed.candidates, [source])
    pending = set() if resolved else {"decision:required_pages", "decision:content_owner"}
    assert {row.id for row in result.requirements if row.status != "confirmed"} == pending
    assert all(row.status == "missing" and not row.evidence for row in result.requirements if row.id in pending)
    assert {q.requirement_id for q in generate_clarification_questions(result.requirements)} == pending
    assert calculate_readiness(result).score == score
    assert not result.unsupported_candidates
    assert all(source.text[span.start:span.end] == span.quote for row in result.requirements for span in row.evidence)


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
