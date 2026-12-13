"""Orchestrate offline-testable analysis without coupling it to HTTP endpoints."""

from dataclasses import dataclass, replace
from uuid import uuid4

from ..config.categories import ProjectContext
from ..config.settings import Settings
from ..engine.brief_generator import generate_deliverables_checklist, generate_project_brief
from ..engine.clarification_history import ClarificationHistory
from ..engine.clarification_question_generator import generate_clarification_questions
from ..engine.missing_decision_analyser import DecisionAnalysis, analyse_missing_decisions
from ..engine.readiness_calculator import calculate_readiness
from ..engine.requirement_extractor import extract_requirements
from ..schemas.analysis import Analysis, Question
from .llm_provider import LLMProvider

INCOMPLETE_WARNING = "Some conflicting details couldn’t be verified. Review the original request before relying on this plan."

@dataclass(frozen=True)
class ClarificationPlan:
    decisions: DecisionAnalysis
    questions: tuple[Question, ...]


async def build_decisions(
    history: ClarificationHistory, *, settings: Settings,
    provider: LLMProvider | None = None, context: ProjectContext | None = None,
) -> DecisionAnalysis:
    extraction = await extract_requirements(
        history.sources, settings=settings, provider=provider, clarifications=history.answers,
    )
    decisions = analyse_missing_decisions(
        extraction.candidates, history.sources, context=context, clarifications=history.answers,
    )
    return replace(decisions, incomplete=extraction._incomplete)


async def build_clarification_plan(
    history: ClarificationHistory, *, settings: Settings,
    provider: LLMProvider | None = None, context: ProjectContext | None = None,
) -> ClarificationPlan:
    decisions = await build_decisions(history, settings=settings, provider=provider, context=context)
    return ClarificationPlan(decisions, generate_clarification_questions(decisions.requirements, history.answers, history.sources))


async def build_analysis(
    history: ClarificationHistory,
    *,
    settings: Settings,
    provider: LLMProvider | None = None,
    context: ProjectContext | None = None,
    analysis_id: str | None = None,
    revision: int = 1,
) -> Analysis:
    """Generate and validate the output snapshot from the current source history."""
    decisions = await build_decisions(history, settings=settings, provider=provider, context=context)
    return assemble_analysis(history, decisions, analysis_id=analysis_id, revision=revision)


def assemble_analysis(
    history: ClarificationHistory, decisions: DecisionAnalysis, *, analysis_id: str | None, revision: int,
) -> Analysis:
    requirements = decisions.requirements
    questions = generate_clarification_questions(requirements, history.answers, history.sources)
    readiness = calculate_readiness(decisions)
    return Analysis(
        analysis_id=analysis_id if analysis_id is not None else str(uuid4()),
        revision=revision,
        sources=list(history.sources),
        requirements=list(requirements),
        questions=list(questions),
        readiness=readiness,
        brief=generate_project_brief(requirements, questions, readiness),
        checklist=generate_deliverables_checklist(requirements),
        warnings=["Readiness measures category completion and is a planning heuristic."] + (
            [INCOMPLETE_WARNING]
            if decisions.incomplete else []
        ),
        clarifications=list(history.answers),
    )
