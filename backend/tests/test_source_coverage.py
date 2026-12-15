import pytest

from app.config.categories import Category
from app.engine.clarification_question_generator import generate_clarification_questions
from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.engine.readiness_calculator import calculate_readiness
from app.schemas.analysis import RequirementStatus, ScopePriority
from app.schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate


def audit(text, candidates=()):
    source = prepare_original(text)
    result = analyse_missing_decisions(candidates, [source])
    for item in result.requirements:
        for span in item.evidence:
            assert source.text[span.start:span.end] == span.quote
    return result


def test_source_coverage_recovers_independent_technical_and_financial_decisions():
    directives = (
        "Programming language: Python.", "Backend framework: Django.", "Use PostgreSQL.",
        "The portal must respond within 150 ms.", "Pilot deadline: 23 April 2027.",
        "Final delivery deadline: 17 May 2027.", "Fixed development budget: INR 25,000.",
        "INR 2,000 after handover.", "Project owner: Équipe Montréal.",
        "Acceptance criteria: process 20 sample requests without errors.",
    )
    result = audit("📋 Build a records portal.\n" + "\n".join(directives))
    grounded = {
        span.quote: row for row in result.requirements if row.status == RequirementStatus.CONFIRMED
        for span in row.evidence
    }
    assert set(directives) <= grounded.keys()
    assert len({grounded[line].id for line in directives}) == len(directives)
    assert grounded[directives[4]].id != "decision:delivery_deadline"
    assert grounded[directives[5]].id == "decision:delivery_deadline"
    assert grounded[directives[6]].id == "decision:budget"
    assert grounded[directives[7]].id != "decision:budget"
    assert not result.coverage_limited
    assert calculate_readiness(result).score <= 100


@pytest.mark.parametrize("text", [
    "Example: Programming language: Python.",
    "Background: Fixed development budget: INR 25,000.",
    "Compare PostgreSQL and MySQL.",
    "The application displays the project owner name.",
    "The owner field is a text field.",
    "Database: PostgreSQL if the hosting team approves.",
    "Frontend framework: React or Vue.",
])
def test_reference_and_uncertain_words_do_not_confirm_project_commitments(text):
    result = audit(text)
    assert all(row.status != RequirementStatus.CONFIRMED for row in result.requirements)


def test_different_database_exclusion_is_separate_and_same_database_conflict_is_not():
    result = audit("Use PostgreSQL. Do not use PostgreSQL. Do not use MongoDB.")
    database_rows = [row for row in result.requirements if row.category == Category.CONSTRAINTS_INTEGRATIONS
                     and row.evidence]
    conflict, = [row for row in database_rows if row.status == RequirementStatus.UNCLEAR]
    exclusion, = [row for row in database_rows if row.status == RequirementStatus.CONFIRMED]
    assert {evidence.quote for evidence in conflict.evidence} == {"Use PostgreSQL.", "Do not use PostgreSQL."}
    assert exclusion.requirement == "Do not use MongoDB."
    assert exclusion.scope_priority.value == ScopePriority.OUT_OF_SCOPE
    assert conflict.id in result.blocker_ids


def test_competing_labelled_database_choices_do_not_confirm_technical_scope():
    result = audit("Database: PostgreSQL. Database: MySQL.")
    decision = next(row for row in result.requirements if row.id == "decision:constraints_or_integrations")
    assert decision.status == RequirementStatus.UNCLEAR
    assert {span.quote for span in decision.evidence} == {"Database: PostgreSQL.", "Database: MySQL."}


def test_one_budget_statement_with_options_is_unclear_without_claiming_a_conflict():
    result = audit("Project budget: USD 4,000 or USD 5,000.")
    budget = next(row for row in result.requirements if row.id == "decision:budget")
    assert budget.status == RequirementStatus.UNCLEAR
    assert "stated alternatives" in budget.reason and "contradiction" not in budget.reason


def test_equivalent_model_candidate_and_source_assertion_preserve_one_decision():
    source = prepare_original("Build a website. Frontend framework: React. Backend framework: FastAPI.")
    clause = "Frontend framework: React."
    candidate = RequirementCandidate(
        category=Category.FUNCTIONAL_FEATURES, statement=clause, basis=CandidateBasis.EXPLICIT,
        evidence=[CandidateQuote(source_id=source.source_id, quote=clause)],
        ambiguity=None, potential_conflict=None,
    )
    result = analyse_missing_decisions([candidate], [source])
    technical = [row for row in result.requirements if row.category == Category.CONSTRAINTS_INTEGRATIONS]
    assert {row.requirement for row in technical} == {clause, "Backend framework: FastAPI."}
    assert len(technical) == 2 and all(row.status == RequirementStatus.CONFIRMED for row in technical)


def test_conflicting_named_owners_keep_both_instructions_visible():
    source = prepare_original("Project owner: The records team. Project owner: The finance team.")
    result = analyse_missing_decisions([], [source])
    owner = next(row for row in result.requirements if row.id == "decision:responsibility_owner")
    question = next(q for q in generate_clarification_questions(result.requirements, sources=[source])
                    if q.requirement_id == owner.id)
    assert owner.status == RequirementStatus.UNCLEAR
    assert {span.quote for span in question.conflict_evidence} == {span.quote for span in owner.evidence}
