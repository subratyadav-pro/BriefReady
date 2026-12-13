"""Generate stable, prioritized questions for unresolved SRS decisions."""

from collections.abc import Sequence
from itertools import combinations
import re

from ..config.categories import Category
from ..config.decision_rules import DECISIONS
from ..config.feature_rules import standalone_implementation_choice
from ..schemas.analysis import Priority, Question, Requirement, RequirementStatus
from .ambiguity_detector import ANSWER_RECONCILIATION_REASON, CONTRADICTION_REASON
from .conflict_reconciliation import UNVERIFIED_CONFLICT_WARNING, instruction
from .missing_decision_analyser import SLOT_PREFIX
from .requirement_classifier import OPPOSITE_STATEMENT_REASON

CATEGORY_ORDER = {category: index for index, category in enumerate(Category)}
CONFLICT_REASONS = (ANSWER_RECONCILIATION_REASON, CONTRADICTION_REASON, OPPOSITE_STATEMENT_REASON)
IMPLEMENTATION_QUESTIONS = (
    (r"\bnotification\s+(?:delivery\s+)?(?:service|provider)\b", "Which service should send the notifications?"),
    (r"\bnotification\s+(?:delivery\s+)?(?:channel|method)\b", "How should notifications be delivered?"),
    (r"\b(?:authentication|login|log[ -]in|sign[ -]in)\s+(?:method|mechanism)\b", "Which sign-in method should we use?"),
    (r"\b(?:authentication|login|log[ -]in|sign[ -]in)\s+(?:provider|service)\b", "Which service should handle sign-in?"),
    (r"\b(?:mobile|target)\s+platform\b", "Which platform should we build for?"),
    (r"\bdatabase\b", "Which database should the project use?"),
    (r"\b(?:export|report|file)\s+format\b", "Which file format should we use?"),
)


def _question_pair(quotes: list[str]) -> tuple[str, str] | None:
    bounded = [quote for quote in quotes if len(quote) <= 180]
    instructions = {quote: instruction(quote) for quote in bounded}
    for first, second in combinations(bounded, 2):
        left, right = instructions[first], instructions[second]
        if left and right and left.scope == right.scope and left.negative != right.negative:
            return first, second
    # Preserve review of existing two-quote semantic conflicts outside the polarity grammar.
    if len(quotes) == len(bounded) == 2 and any(value is None for value in instructions.values()):
        return bounded[0], bounded[1]
    return None


def _implementation_question(requirement: Requirement) -> str | None:
    choices = {
        question for span in requirement.evidence if standalone_implementation_choice(span.quote)
        for pattern, question in IMPLEMENTATION_QUESTIONS if re.search(pattern, span.quote, re.I)
    }
    return next(iter(choices)) if len(choices) == 1 else None


def _question_text(requirement: Requirement) -> str:
    key = requirement.id.removeprefix(SLOT_PREFIX) if requirement.id.startswith(SLOT_PREFIX) else ""
    rule = DECISIONS.get(key)
    conflict = any(reason in requirement.reason for reason in CONFLICT_REASONS)
    quotes = list(dict.fromkeys(span.quote for span in requirement.evidence))
    if conflict and requirement.category == Category.FUNCTIONAL_FEATURES:
        if pair := _question_pair(quotes):
            first, second = (" ".join(quote.split()) for quote in pair)
            return f'We found two conflicting instructions. “{first}” and “{second}” both appear in what you shared. Which should we follow?'
    if UNVERIFIED_CONFLICT_WARNING in requirement.reason and len(quotes) == 1 and len(quotes[0]) <= 180:
        excerpt = " ".join(quotes[0].split())
        return f'You wrote “{excerpt}” Should we follow that instruction or change it?'
    if not conflict and requirement.category == Category.CONSTRAINTS_INTEGRATIONS:
        if specific := _implementation_question(requirement):
            return specific
    if rule:
        return rule.conflict_question if conflict else rule.question

    label = " ".join(requirement.requirement.split()).rstrip(".!?")
    if len(label) > 100:
        label = label[:100].rsplit(" ", 1)[0] + "..."
    if conflict:
        return f'Which version of "{label}" should take precedence?'
    return f'What specific outcome or constraint should apply to "{label}"?'


def generate_clarification_questions(requirements: Sequence[Requirement]) -> tuple[Question, ...]:
    """Return one question per unresolved decision, with blockers first."""
    unresolved = sorted(
        (item for item in requirements if item.status != RequirementStatus.CONFIRMED),
        key=lambda item: (not item.critical, CATEGORY_ORDER[item.category], item.id),
    )
    questions = []
    seen_ids = set()
    seen_text = set()
    for item in unresolved:
        text = _question_text(item)
        if item.id in seen_ids or text.casefold() in seen_text:
            continue
        questions.append(Question(
            id=f"question:{item.id}", requirement_id=item.id, text=text,
            priority=Priority.CRITICAL if item.critical else Priority.NORMAL,
        ))
        seen_ids.add(item.id)
        seen_text.add(text.casefold())
    return tuple(questions)
