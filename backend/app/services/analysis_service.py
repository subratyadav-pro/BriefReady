"""Orchestrate offline-testable analysis without coupling it to HTTP endpoints."""

from dataclasses import dataclass, replace
import logging
import re
from time import monotonic
from unicodedata import normalize
from uuid import uuid4

from ..config.categories import Category, ProjectContext
from ..config.settings import Settings
from ..engine.brief_generator import generate_deliverables_checklist, generate_project_brief
from ..engine.clarification_history import ClarificationHistory
from ..engine.clarification_question_generator import generate_clarification_questions
from ..engine.evidence_validator import decision_passages
from ..engine.missing_decision_analyser import DecisionAnalysis, analyse_missing_decisions, infer_project_context
from ..engine.readiness_calculator import calculate_readiness
from ..engine.requirement_classifier import classify_candidate, classify_missing_decision
from ..engine.requirement_extractor import extract_requirements
from ..schemas.analysis import Analysis, Priority, Question, RequirementStatus
from ..schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate
from .llm_provider import InvalidProviderOutput, LLMProvider, ProviderTimeout, ProviderUnavailable

INCOMPLETE_WARNING = "Some conflicting details couldn’t be verified. Review the original request before relying on this plan."
COVERAGE_WARNING = "We verified only part of your request. Review the details below before relying on this plan."
logger = logging.getLogger("uvicorn.error.briefready.analysis")
LOCAL_ANALYSIS_WARNING = "This limited plan uses your original words and still needs review."
AI_UNAVAILABLE_WARNING = "AI analysis is temporarily unavailable. You can start with this limited plan."
APP_QUOTA_WARNING = "AI usage limit reached. BriefReady reached its daily analysis allowance. This basic plan uses details we could verify without AI."
PROVIDER_QUOTA_WARNING = "AI usage limit reached. Gemini reported a quota limit. This basic plan uses details we could verify without AI."
APP_IDEA = re.compile(
    r"(?:(?:please )?(?:i |we )?(?:(?:want|wnat|wnt) to |wanna |would like to |need to )?"
    r"(?:make|build|create|develop)(?: me| us)? |(?:i |we )?(?:need|want) )"
    r"(?:(?:an?|the) )?(?P<kind>mobile app|app|aplication|application|website|web site|web app|"
    r"software(?: project)?|s/w)",
)


def starter_kind(text: str) -> str | None:
    """Recognize bare project intent without changing the evidence source."""
    value = " ".join(normalize("NFKC", text).casefold().split()).rstrip(".!?। ")
    if hindi := re.fullmatch(r"(?:मुझे|हमें) (?:एक )?(ऐप|एप|वेबसाइट|सॉफ्टवेयर) (?:बनाना|बनानी) है", value):
        return {"ऐप": "app", "एप": "app", "वेबसाइट": "website", "सॉफ्टवेयर": "software project"}[hindi[1]]
    if hinglish := re.fullmatch(r"(?:mujhe|humein|hamein) (?:ek )?(app|website|software) (?:banana|banani) hai", value):
        return "software project" if hinglish[1] == "software" else hinglish[1]
    match = APP_IDEA.fullmatch(value)
    if not match:
        return None
    kind = match["kind"]
    if kind in {"website", "web site", "web app"}:
        return "web app" if kind == "web app" else "website"
    return "software project" if kind.startswith("software") or kind == "s/w" else "app"


def _verified_passage(
    passage: tuple[str, int, int, str], verified: set[tuple[str, int, int, str]],
) -> bool:
    if passage in verified:
        return True
    source_id, start, _, wording = passage
    parts = [(left, right) for left, right in decision_passages(wording) if wording[left:right].strip()]
    if len(parts) < 2:
        return False
    cursor = 0
    for left, right in parts:
        raw = wording[left:right]
        if wording[cursor:left].strip(" ;\r\n\t"):
            return False
        trim_left = left + len(raw) - len(raw.lstrip())
        trim_right = right - (len(raw) - len(raw.rstrip()))
        if (source_id, start + trim_left, start + trim_right, raw.strip()) not in verified:
            return False
        cursor = right
    return not wording[cursor:].strip(" ;\r\n\t")


APP_STARTER_QUESTIONS = {
    "decision:project_objective": (Category.OBJECTIVE_SCOPE, "Project purpose", "What should the {kind} help people accomplish?"),
    "decision:target_users": (Category.OBJECTIVE_SCOPE, "Target users", "Who will use the {kind}?"),
    "decision:platform": (Category.CONSTRAINTS_INTEGRATIONS, "Platform", "{platform_question}"),
    "decision:core_functionality": (Category.FUNCTIONAL_FEATURES, "Required features", "What should people be able to do in the first version?"),
    "decision:budget": (Category.BUDGET, "Budget", "What budget and currency should the team plan for?"),
    "decision:delivery_deadline": (Category.TIMELINE, "Delivery timeline", "When do you need the first version?"),
}

STARTER_PLATFORM_QUESTIONS = {
    "website": "Which devices or browsers should your website support?",
    "web app": "Which devices or browsers should your web app support?",
}


class UnusableAnalysis(InvalidProviderOutput):
    """Extraction left no reliable coverage for a new analysis."""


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
    verified = {(span.source_id, span.start, span.end, span.quote)
                for item in decisions.requirements if item.status == RequirementStatus.CONFIRMED
                for span in item.evidence
                if span.quote.strip() in {statement.strip() for statement in item.requirement.split(" / ")}}
    source_incomplete = extraction._coverage_limited and (
        not extraction._uncovered or not all(_verified_passage(passage, verified) for passage in extraction._uncovered)
    )
    return replace(decisions, incomplete=extraction._incomplete, source_incomplete=source_incomplete,
                   coverage_limited=bool(decisions.coverage_limited or source_incomplete or decisions.unsupported_candidates
                                         or not decisions.supported_candidates))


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
    deadline = monotonic() + settings.llm_timeout_seconds
    if settings.limited_analysis_enabled and starter_kind(history.sources[0].text):
        return _limited_analysis(history, analysis_id=analysis_id, revision=revision)
    try:
        decisions = await build_decisions(history, settings=settings, provider=provider, context=context)
    except (ProviderUnavailable, ProviderTimeout) as exc:
        if not settings.limited_analysis_enabled:
            raise
        logger.warning("Using limited analysis after provider failure kind=%s upstream_status=%s",
                       type(exc).__name__, exc.upstream_status)
        return _limited_analysis(history, analysis_id=analysis_id, revision=revision, ai_unavailable=True)
    if not (decisions.supported_candidates or decisions.recovered_decisions):
        raise UnusableAnalysis("No stated decision could be verified.", stage="coverage")
    if not decisions.supported_candidates or decisions.source_incomplete:
        # With no usable extraction, retain recovered facts without declaring gaps
        # that may only exist because the extraction missed part of the request.
        decisions = replace(decisions, requirements=tuple(
            item for item in decisions.requirements if item.status != RequirementStatus.MISSING
        ))
    analysis = assemble_analysis(history, decisions, analysis_id=analysis_id, revision=revision)
    if monotonic() >= deadline:
        raise ProviderTimeout("The analysis deadline expired.")
    return analysis


def quota_limited_analysis(history: ClarificationHistory, *, internal: bool) -> Analysis | None:
    analysis = _limited_analysis(history, analysis_id=None, revision=1)
    if not any(item.status == RequirementStatus.CONFIRMED and item.evidence for item in analysis.requirements):
        return None
    analysis.warnings.append(APP_QUOTA_WARNING if internal else PROVIDER_QUOTA_WARNING)
    return analysis


def _limited_analysis(
    history: ClarificationHistory, *, analysis_id: str | None, revision: int, ai_unavailable: bool = False,
) -> Analysis:
    original = history.sources[0]
    idea = original.text.strip()
    simple_idea = starter_kind(idea) is not None
    context = infer_project_context(history.sources)
    if simple_idea:
        context = replace(context, budget_relevant=True, has_constraints_or_integrations=True)
    decisions = analyse_missing_decisions([], history.sources, context=context)
    if simple_idea:
        candidate = RequirementCandidate(
            category=Category.DELIVERABLES, statement=idea, basis=CandidateBasis.EXPLICIT,
            evidence=[CandidateQuote(source_id=original.source_id, quote=idea)],
            ambiguity="The scope of the project still needs to be defined.", potential_conflict=None,
        )
        grounded = classify_candidate(candidate, history.sources, requirement_id="decision:deliverables")
        gaps = tuple(classify_missing_decision(
            requirement_id=key, category=category, decision=label,
            reason="The short request does not give this project detail.",
            critical=key in {"decision:project_objective", "decision:platform", "decision:core_functionality"},
        ) for key, (category, label, _) in APP_STARTER_QUESTIONS.items())
        requirements = (grounded,) + gaps
    else:
        requirements = tuple(
            item.model_copy(update={
                "status": RequirementStatus.UNCLEAR,
                "reason": "The limited check could not verify this detail. Review the request before treating it as missing.",
            }) if item.status == RequirementStatus.MISSING else item
            for item in decisions.requirements
        )
    return assemble_analysis(history, replace(decisions, requirements=requirements, coverage_limited=True),
                             analysis_id=analysis_id, revision=revision, local_analysis=True, ai_unavailable=ai_unavailable)


def assemble_analysis(
    history: ClarificationHistory, decisions: DecisionAnalysis, *, analysis_id: str | None, revision: int,
    local_analysis: bool = False, ai_unavailable: bool = False,
) -> Analysis:
    requirements = decisions.requirements
    questions = generate_clarification_questions(requirements, history.answers, history.sources)
    if local_analysis and (kind := starter_kind(history.sources[0].text)):
        active = {item.id: item for item in requirements if item.status != RequirementStatus.CONFIRMED}
        questions = tuple(Question(
            id=f"question:{key}", requirement_id=key, text=prompt.format(
                kind=kind, platform_question=STARTER_PLATFORM_QUESTIONS.get(
                    kind, "Should it run on the web, Android, iPhone, or another platform?",
                ),
            ),
            priority=Priority.CRITICAL if active[key].critical else Priority.NORMAL,
        ) for key, (_, _, prompt) in APP_STARTER_QUESTIONS.items() if key in active)
    readiness = calculate_readiness(decisions)
    brief = generate_project_brief(
        requirements, questions, readiness, revision=revision,
        complete=not (local_analysis or decisions.incomplete or decisions.coverage_limited),
    )
    if local_analysis:
        brief = f"> {LOCAL_ANALYSIS_WARNING}\n\n{brief}"
    return Analysis(
        analysis_id=analysis_id if analysis_id is not None else str(uuid4()),
        revision=revision,
        sources=list(history.sources),
        requirements=list(requirements),
        questions=list(questions),
        readiness=readiness,
        brief=brief,
        checklist=generate_deliverables_checklist(requirements),
        warnings=["Readiness measures category completion and is a planning heuristic."] + (
            [INCOMPLETE_WARNING]
            if decisions.incomplete else []
        ) + ([COVERAGE_WARNING] if decisions.coverage_limited else [])
        + ([LOCAL_ANALYSIS_WARNING] if local_analysis else [])
        + ([AI_UNAVAILABLE_WARNING] if ai_unavailable else []),
        clarifications=list(history.answers),
    )
