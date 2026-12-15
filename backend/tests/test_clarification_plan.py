import asyncio
import json

import pytest

from app.config.categories import Category, ProjectContext
from app.config.settings import Settings
from app.engine.clarification_history import ClarificationHistory
from app.engine.clarification_question_generator import generate_clarification_questions
from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.schemas.analysis import MAX_ANSWERS, Analysis, ClarificationAnswer, Priority, RequirementStatus
from app.services.analysis_service import build_analysis, build_clarification_plan


class FixtureProvider:
    def __init__(self, statements):
        self.statements = statements
        self.calls = []

    async def complete(self, *, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        self.calls.append(sources)
        return json.dumps({"candidates": [
            {
                "category": category, "statement": quote, "basis": "explicit",
                "evidence": [{"source_id": sources[0]["source_id"], "quote": quote}],
                "ambiguity": None, "potential_conflict": None,
            }
            for category, quote in self.statements
        ]})


def build(history, provider):
    return asyncio.run(build_clarification_plan(history, settings=Settings(), provider=provider))


def test_offline_chain_from_input_to_ordered_questions(sample_requests):
    text = sample_requests["phase5-commerce"]
    source = prepare_original(text)
    provider = FixtureProvider([
        ("functional_features", "online payments"),
        ("design_ux", "Make it modern"),
        ("timeline", "Deliver ASAP"),
    ])
    plan = build(ClarificationHistory((source,)), provider)
    by_id = {item.id: item for item in plan.decisions.requirements}
    questions = {question.requirement_id: question for question in plan.questions}
    assert by_id["decision:payment_functionality"].status == RequirementStatus.CONFIRMED
    assert "decision:payment_functionality" not in questions
    assert questions["decision:payment_provider"].text == "Which payment provider should the checkout use?"
    assert questions["decision:delivery_deadline"].priority == Priority.CRITICAL
    assert questions["decision:delivery_deadline"].text == "What is the required delivery date?"
    assert questions["decision:design_expectations"].priority == Priority.NORMAL
    assert [question.priority for question in plan.questions] == sorted(question.priority for question in plan.questions)
    assert set(questions) <= set(by_id)
    assert len(questions) == len(plan.questions)
    assert len({question.text.casefold() for question in plan.questions}) == len(plan.questions)
    span, = by_id["decision:payment_functionality"].evidence
    assert text[span.start:span.end] == "online payments"
    assert provider.calls[0][0]["text"] == text


def test_question_order_and_ids_survive_duplicate_or_reordered_input():
    source = prepare_original("Build an online store.")
    result = analyse_missing_decisions([], [source])
    questions = generate_clarification_questions(result.requirements)
    repeated = (*result.requirements, *result.requirements)
    assert generate_clarification_questions(tuple(reversed(repeated))) == questions
    assert [question.requirement_id for question in questions if question.priority == Priority.CRITICAL] == [
        "decision:scope", "decision:payment_provider", "decision:delivery_deadline",
        "decision:acceptance_criteria",
    ]


def test_history_and_conflicting_deadline_budget_questions():
    source = prepare_original("  Deliver by January 15, 2027. The budget is USD 5,000.\r\n")
    provider = FixtureProvider([
        ("timeline", "Deliver by January 15, 2027."),
        ("budget", "The budget is USD 5,000."),
    ])
    history = ClarificationHistory((source,))
    initial = build(history, provider)
    assert all(item.status == RequirementStatus.CONFIRMED for item in initial.decisions.requirements
               if item.id in {"decision:delivery_deadline", "decision:budget"})
    assert all(item.requirement_id not in {"decision:delivery_deadline", "decision:budget"}
               for item in initial.questions)

    revised = history.record(
        [ClarificationAnswer(requirement_id="decision:delivery_deadline", answer="  January 22, 2027.\n"),
         ClarificationAnswer(requirement_id="decision:budget", answer="USD 6,000.")],
        requirements=initial.decisions.requirements, questions=initial.questions,
    )
    updated = build(revised, provider)
    assert history.sources == (source,) and not history.answers
    assert revised.sources[0] is source
    assert revised.sources[1].text == "  January 22, 2027.\n"
    assert revised.answers[0].source_id == revised.sources[1].source_id
    assert revised.answers[1].source_id == revised.sources[2].source_id
    by_id = {item.id: item for item in updated.decisions.requirements}
    questions = {question.requirement_id: question for question in updated.questions}
    assert by_id["decision:delivery_deadline"].status == RequirementStatus.UNCLEAR
    assert by_id["decision:budget"].status == RequirementStatus.UNCLEAR
    assert "take precedence" in questions["decision:delivery_deadline"].text
    assert "replace the earlier figures" in questions["decision:budget"].text
    assert provider.calls[1][0] == provider.calls[0][0]


def test_omitted_bare_answer_is_unclear_instead_of_missing():
    source = prepare_original("Build a portfolio website.")
    original = ClarificationHistory((source,))
    initial = build(original, FixtureProvider([]))
    question = next(question for question in initial.questions if question.requirement_id == "decision:delivery_deadline")
    revised = original.record([
        ClarificationAnswer(requirement_id=question.requirement_id, question_id=question.id, answer="Friday"),
    ], requirements=initial.decisions.requirements, questions=initial.questions)
    updated = build(revised, FixtureProvider([]))
    deadline = next(item for item in updated.decisions.requirements if item.id == question.requirement_id)
    assert deadline.status == RequirementStatus.UNCLEAR
    assert deadline.evidence[0].quote == "Friday"
    assert revised.answers[0].question_id == question.id
    assert next(item for item in updated.questions if item.requirement_id == deadline.id).id == question.id


def test_history_rejects_invalid_references_and_enforces_session_limit():
    source = prepare_original("Build an app.")
    history = ClarificationHistory((source,))
    result = analyse_missing_decisions([], [source], context=ProjectContext())
    questions = generate_clarification_questions(result.requirements)
    valid = ClarificationAnswer(requirement_id=questions[0].requirement_id, question_id=questions[0].id, answer="June.")
    wrong = valid.model_copy(update={"question_id": questions[1].id})
    with pytest.raises(ValueError, match="linked question"):
        history.record([wrong], requirements=result.requirements, questions=questions)
    unknown = valid.model_copy(update={"requirement_id": "unknown"})
    with pytest.raises(ValueError, match="current requirement"):
        history.record([unknown], requirements=result.requirements, questions=questions)
    duplicate = history.record([valid, valid], requirements=result.requirements, questions=questions)
    assert len(duplicate.answers) == 1
    distinct = [valid.model_copy(update={"answer": f"Option {index}."}) for index in range(MAX_ANSWERS)]
    full = history.record(distinct, requirements=result.requirements, questions=questions)
    assert len(full.answers) == MAX_ANSWERS
    assert len({answer.id for answer in full.answers}) == MAX_ANSWERS
    with pytest.raises(ValueError, match="session answer limit"):
        full.record([valid], requirements=result.requirements, questions=questions)
    assert history.sources == (source,)
    assert not history.answers

def test_linked_answer_can_resolve_missing_decision_under_same_id():
    source = prepare_original("Build an online store.")
    initial = analyse_missing_decisions([], [source])
    history = ClarificationHistory((source,))
    questions = generate_clarification_questions(initial.requirements)
    question = next(item for item in questions if item.requirement_id == "decision:payment_provider")
    revised = history.record([
        ClarificationAnswer(requirement_id=question.requirement_id, question_id=question.id,
                            answer="Use Stripe."),
    ], requirements=initial.requirements, questions=questions)

    class AnswerProvider:
        async def complete(self, *, source_data, **kwargs):
            answer = json.loads(source_data)["sources"][-1]
            return json.dumps({"candidates": [{
                "category": "constraints_integrations", "statement": answer["text"],
                "basis": "explicit", "evidence": [{"source_id": answer["source_id"], "quote": answer["text"]}],
                "ambiguity": None, "potential_conflict": None,
            }]})

    updated = build(revised, AnswerProvider())
    provider = next(item for item in updated.decisions.requirements if item.id == question.requirement_id)
    assert provider.status == RequirementStatus.CONFIRMED
    assert provider.evidence[0].source_id == revised.answers[0].source_id
    assert not any(item.id == question.id for item in updated.questions)


def test_offline_pipeline_returns_validated_analysis_and_regenerates_from_history():
    original_text = "Build a portfolio website. Include Home and Contact pages. Deliver ASAP.\r\n"
    source = prepare_original(original_text)
    history = ClarificationHistory((source,))
    provider = FixtureProvider([
        ("deliverables", "Build a portfolio website."),
        ("deliverables", "Include Home and Contact pages."),
        ("timeline", "Deliver ASAP."),
    ])
    settings = Settings()
    first = asyncio.run(build_analysis(history, settings=settings, provider=provider))
    assert Analysis.model_validate_json(first.model_dump_json()) == first
    assert first.sources[0].text == original_text
    assert first.revision == 1
    assert first.readiness.resolved_categories == 1
    assert "decision:delivery_deadline" in first.readiness.blocker_ids
    assert {item.requirement_id for item in first.checklist} == {"decision:deliverables", "decision:required_pages"}
    assert "Include Home and Contact pages." in first.brief
    question = next(item for item in first.questions if item.requirement_id == "decision:delivery_deadline")
    revised_history = history.record([
        ClarificationAnswer(requirement_id=question.requirement_id, question_id=question.id,
                            answer="Deliver by 2027-01-15."),
    ], requirements=first.requirements, questions=first.questions)

    class RevisedProvider(FixtureProvider):
        async def complete(self, **request):
            result = json.loads(await super().complete(**request))
            answer = self.calls[-1][-1]
            result["candidates"].append({
                "category": "timeline", "statement": answer["text"], "basis": "explicit",
                "evidence": [{"source_id": answer["source_id"], "quote": answer["text"]}],
                "ambiguity": None, "potential_conflict": None,
            })
            return json.dumps(result)

    updated_provider = RevisedProvider(provider.statements[:2])
    updated = asyncio.run(build_analysis(
        revised_history, settings=settings, provider=updated_provider,
        analysis_id=first.analysis_id, revision=first.revision + 1,
    ))
    assert Analysis.model_validate_json(updated.model_dump_json()) == updated
    assert updated.analysis_id == first.analysis_id and updated.revision == 2
    assert updated.sources[0].text == original_text
    assert updated.clarifications[0].source_id == updated.sources[1].source_id
    assert updated.readiness.resolved_categories == first.readiness.resolved_categories + 1
    assert "decision:delivery_deadline" not in updated.readiness.blocker_ids
    assert all(item.id != question.id for item in updated.questions)
    assert "Deliver by 2027-01-15. (` decision:delivery_deadline `)" in updated.brief
    assert "What is the required delivery date?" not in updated.brief
    assert updated.checklist == first.checklist
