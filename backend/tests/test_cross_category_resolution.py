import pytest

from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.schemas.extraction import CandidateQuote, RequirementCandidate


@pytest.mark.parametrize(("category", "text", "target", "status"), [
    ("design_ux", "The first release covers named bookings and cancellations.", "scope", "confirmed"),
    ("design_ux", "Payment gateway: Stripe.", "payment_provider", "confirmed"),
    ("deliverables", "Final delivery deadline: 12 February 2027.", "delivery_deadline", "confirmed"),
    ("constraints_integrations", "The client will provide launch photographs.", "content_owner", "confirmed"),
    ("functional_features", "Acceptance test passes when 100 records import without duplicates.", "acceptance_criteria", "confirmed"),
    ("design_ux", "The navigation bar must contain Schedule, Tickets and Account.", "required_pages", "confirmed"),
    ("design_ux", "Use the navigation labels Schedule and Tickets as headings on the same page.", "required_pages", "missing"),
    ("constraints_integrations", "Public pages must load within 2 seconds.", "required_pages", "missing"),
    ("design_ux", "A navigation bar containing links to external websites.", "required_pages", "missing"),
    ("constraints_integrations", "We might consider Stripe as the payment provider.", "payment_provider", "unclear"),
])
def test_cross_category_evidence_depends_on_the_decision(category, text, target, status):
    source = prepare_original(f"Build an online store website. Accept online payments. {text}")
    candidate = RequirementCandidate(category=category, basis="explicit", statement=text, ambiguity=None,
                                     potential_conflict=None, evidence=[CandidateQuote(source_id=source.source_id, quote=text)])
    result = analyse_missing_decisions([candidate], [source])
    row, = [r for r in result.requirements if r.id == f"decision:{target}"]
    assert row.status == status
    if status == "confirmed":
        assert text in [e.quote for e in row.evidence]
        assert sum(any(e.quote == text for e in r.evidence) for r in result.requirements) == 1
    assert all(source.text[e.start:e.end] == e.quote for r in result.requirements for e in r.evidence)


def test_opposing_page_instructions_remain_unresolved_across_categories():
    clauses = ["Include an FAQ page.", "Do not include an FAQ page."]
    source = prepare_original("Build a website. " + " ".join(clauses))
    candidates = [RequirementCandidate(category=category, basis="explicit", statement=text, ambiguity=None,
                                       potential_conflict=None, evidence=[CandidateQuote(source_id=source.source_id, quote=text)])
                  for category, text in zip(["design_ux", "functional_features"], clauses, strict=True)]
    result = analyse_missing_decisions(candidates, [source])
    row, = [r for r in result.requirements if r.id == "decision:required_pages"]
    assert row.status == "unclear"
    assert {e.quote for e in row.evidence} == set(clauses)


def test_summary_of_decision_state_does_not_count_as_a_requirement():
    quote = "There are no outstanding decisions within the approved scope."
    source = prepare_original(quote)
    candidate = RequirementCandidate(category="objective_scope", basis="explicit", statement=quote, ambiguity=None,
                                     potential_conflict=None, evidence=[CandidateQuote(source_id=source.source_id, quote=quote)])
    result = analyse_missing_decisions([candidate], [source])
    assert all(r.status != "confirmed" for r in result.requirements)
