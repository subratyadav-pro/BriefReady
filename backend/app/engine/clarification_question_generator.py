"""Generate stable, prioritized questions for unresolved SRS decisions."""

from collections.abc import Sequence

from ..config.categories import Category
from ..config.decision_rules import DECISIONS
from ..schemas.analysis import Priority, Question, Requirement, RequirementStatus
from .ambiguity_detector import ANSWER_RECONCILIATION_REASON, CONTRADICTION_REASON
from .missing_decision_analyser import SLOT_PREFIX
from .requirement_classifier import OPPOSITE_STATEMENT_REASON

CATEGORY_ORDER = {category: index for index, category in enumerate(Category)}
CONFLICT_REASONS = (ANSWER_RECONCILIATION_REASON, CONTRADICTION_REASON, OPPOSITE_STATEMENT_REASON)


def _question_text(requirement: Requirement) -> str:
    key = requirement.id.removeprefix(SLOT_PREFIX) if requirement.id.startswith(SLOT_PREFIX) else ""
    rule = DECISIONS.get(key)
    conflict = any(reason in requirement.reason for reason in CONFLICT_REASONS)
    if conflict and requirement.category == Category.FUNCTIONAL_FEATURES:
        quotes = list(dict.fromkeys(span.quote for span in requirement.evidence))
        if len(quotes) == 2 and all(len(quote) <= 180 for quote in quotes):
            first, second = (" ".join(quote.split()) for quote in quotes)
            return f'We found two conflicting instructions. “{first}” and “{second}” both appear in what you shared. Which should we follow?'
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
