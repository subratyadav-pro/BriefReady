"""Phase 5 orchestration for requirement decisions and questions."""

from dataclasses import dataclass

from ..config.categories import ProjectContext
from ..config.settings import Settings
from ..engine.clarification_history import ClarificationHistory
from ..engine.clarification_question_generator import generate_clarification_questions
from ..engine.missing_decision_analyser import DecisionAnalysis, analyse_missing_decisions
from ..engine.requirement_extractor import extract_requirements
from ..schemas.analysis import Question
from .llm_provider import LLMProvider


@dataclass(frozen=True)
class ClarificationPlan:
    decisions: DecisionAnalysis
    questions: tuple[Question, ...]


async def build_clarification_plan(
    history: ClarificationHistory,
    *,
    settings: Settings,
    provider: LLMProvider | None = None,
    context: ProjectContext | None = None,
) -> ClarificationPlan:
    extraction = await extract_requirements(history.sources, settings=settings, provider=provider)
    decisions = analyse_missing_decisions(
        extraction.candidates, history.sources, context=context, clarifications=history.answers,
    )
    return ClarificationPlan(decisions, generate_clarification_questions(decisions.requirements))
