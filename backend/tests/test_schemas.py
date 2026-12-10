import pytest
from pydantic import ValidationError

from app.config.categories import Category, ProjectContext, category_rules
from app.schemas.analysis import Analysis, MAX_ANSWERS
from app.schemas.requests import RefineRequest


def test_context_rules_keep_category_order_and_require_commerce_decisions():
    commerce = {rule.category: rule for rule in category_rules(ProjectContext(
        has_user_interface=True, is_commerce=True, budget_relevant=True, needs_content=True,
    ))}
    report = {rule.category: rule for rule in category_rules(ProjectContext())}
    assert list(commerce) == list(Category)
    assert "payment_functionality" in commerce[Category.FUNCTIONAL_FEATURES].required_decisions
    assert "payment_provider" in commerce[Category.CONSTRAINTS_INTEGRATIONS].required_decisions
    assert "content_owner" in commerce[Category.RESPONSIBILITIES_CONTENT].required_decisions
    for category in (Category.DESIGN_UX, Category.BUDGET, Category.CONSTRAINTS_INTEGRATIONS):
        assert commerce[category].applicable
        assert not report[category].applicable
        assert report[category].reason
    assert "payment_functionality" not in report[Category.FUNCTIONAL_FEATURES].required_decisions


def test_refine_accepts_answer_and_review_edit(analysis_payload):
    payload = RefineRequest(
        previous=analysis_payload,
        answers=[{"requirement_id": "deadline", "question_id": "question-1",
                  "answer": "Launch by 20 January."}],
        edits=[{"requirement_id": "payments", "review_status": "verified"}],
    )
    assert payload.previous.revision == 1
    assert payload.answers[0].answer == "Launch by 20 January."
    assert payload.previous.requirements[0].review_status == "pending"


@pytest.mark.parametrize("changes", [
    {},
    {"answers": [{"requirement_id": "deadline", "answer": " "}]},
    {"answers": [{"requirement_id": "deadline", "answer": "x" * 2_001}]},
    {"answers": [{"requirement_id": "payments", "question_id": "question-1", "answer": "June"}]},
    {"answers": [{"requirement_id": "absent", "answer": "June"}]},
    {"edits": [{"requirement_id": "payments"}]},
    {"edits": [{"requirement_id": "payments", "review_status": "edited", "status": "confirmed"}]},
])
def test_refine_rejects_invalid_changes(analysis_payload, changes):
    with pytest.raises(ValidationError):
        RefineRequest(previous=analysis_payload, **changes)


def test_session_answer_limit_counts_previous_answers(analysis_payload):
    history = []
    for number in range(MAX_ANSWERS):
        answer = "Delivery date is still under discussion."
        source_id = f"answer-source-{number}"
        history.append({"id": f"answer-{number}", "requirement_id": "deadline",
                        "answer": answer, "source_id": source_id})
        analysis_payload["sources"].append({"source_id": source_id, "kind": "clarification", "text": answer})
    analysis_payload["clarifications"] = history
    previous = Analysis.model_validate(analysis_payload)
    with pytest.raises(ValidationError, match="session answer limit"):
        RefineRequest(previous=previous, answers=[{"requirement_id": "deadline", "answer": "June"}])


def test_history_answer_must_match_its_source(analysis_payload):
    analysis_payload["sources"].append({
        "source_id": "answer-source", "kind": "clarification", "text": "Ship in June.",
    })
    analysis_payload["clarifications"] = [{
        "id": "answer-1", "source_id": "answer-source", "requirement_id": "deadline",
        "answer": "Ship in July.",
    }]
    with pytest.raises(ValidationError, match="match its clarification source"):
        Analysis.model_validate(analysis_payload)
