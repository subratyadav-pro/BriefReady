"""Generate stable, prioritized questions for unresolved SRS decisions."""

from collections.abc import Mapping, Sequence
from itertools import combinations
import re

from ..config.categories import Category
from ..config.decision_rules import DECISIONS
from ..config.feature_rules import FEATURE_CONDITION, standalone_implementation_choice
from ..schemas.analysis import (
    Clarification, Evidence, MAX_ANSWER_CHARACTERS, Priority, Question, Requirement, RequirementStatus, Source,
)
from .ambiguity_detector import (
    ANSWER_RECONCILIATION_REASON, CALENDAR_DATE, CONTRADICTION_REASON, MONEY, budget_values, deadline_values,
    integration_choice, numeric_dimension,
)
from .conflict_reconciliation import UNVERIFIED_CONFLICT_WARNING, instruction, verified_instruction
from .evidence_validator import enclosing_clause, index_sources
from .missing_decision_analyser import SLOT_PREFIX
from .requirement_classifier import OPPOSITE_STATEMENT_REASON
from .source_assertions import named_project_owner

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
PAYMENT_PROVIDER = re.compile(
    r"(?:use|choose|connect)\s+(?P<provider>Stripe|PayPal|Razorpay|Adyen|Braintree|Square)"
    r"(?:\s+(?:for (?:online )?payments|as (?:our|the) payment (?:provider|gateway|processor)))?[.!]?", re.I,
)
DEADLINE_LABEL = re.compile(r"(?:deliver (?:by|on)|(?:the )?(?:delivery )?deadline is)?", re.I)
BUDGET_LABEL = re.compile(r"(?:(?:the )?(?:project )?budget is|budget:)?", re.I)


def payment_provider_choice(text: str) -> str | None:
    match = PAYMENT_PROVIDER.fullmatch(text.strip())
    return match["provider"].casefold() if match else None


def conflict_options(requirement: Requirement, sources: Mapping[str, Source]) -> tuple[Evidence, Evidence] | None:
    """Offer a choice only between comparable, verbatim opposing instructions."""
    if not any(reason in requirement.reason for reason in CONFLICT_REASONS):
        return None
    spans = list({span.quote: span for span in requirement.evidence if span.source_id in sources
                  and len(span.quote) <= MAX_ANSWER_CHARACTERS
                  and enclosing_clause(sources[span.source_id], span).strip() == span.quote.strip()}.values())
    for first, second in combinations(spans, 2):
        plain = not any(FEATURE_CONDITION.search(span.quote) for span in (first, second))
        if plain and requirement.id == "decision:delivery_deadline" and all(
            DEADLINE_LABEL.fullmatch(CALENDAR_DATE.sub("", span.quote).strip().removesuffix(".").strip())
            for span in (first, second)
        ):
            one, two = (deadline_values(span.quote) for span in (first, second))
            if len(one) == len(two) == 1 and one != two and all(year for year, _, _ in one | two):
                return first, second
        if plain and requirement.id == "decision:budget" and all(
            BUDGET_LABEL.fullmatch(MONEY.sub("", span.quote).strip().removesuffix(".").strip()) for span in (first, second)
        ):
            one, two = (budget_values(span.quote) for span in (first, second))
            if len(one) == len(two) == 1 and one != two:
                return first, second
        if requirement.id == "decision:payment_provider":
            first_provider, second_provider = (payment_provider_choice(span.quote) for span in (first, second))
            if first_provider and second_provider and first_provider != second_provider:
                return first, second
        if requirement.id == "decision:responsibility_owner":
            one, two = (named_project_owner(span.quote) for span in (first, second))
            if one and two and one != two:
                return first, second
        if plain and requirement.category in (Category.TIMELINE, Category.BUDGET):
            left, right = (numeric_dimension(requirement.category, span.quote) for span in (first, second))
            if left == right and left != "policy":
                parse = deadline_values if requirement.category == Category.TIMELINE else budget_values
                one, two = (parse(span.quote) for span in (first, second))
                if len(one) == len(two) == 1 and one != two and (
                    requirement.category == Category.BUDGET or all(value[0] for value in one | two)
                ):
                    return first, second
        if requirement.category == Category.CONSTRAINTS_INTEGRATIONS:
            left, right = (integration_choice(span.quote) for span in (first, second))
            if left and right and left[0] == right[0] and left[1] != right[1]:
                return first, second
        left, right = (verified_instruction(sources[span.source_id], span) for span in (first, second))
        if left and right and left.scope == right.scope and left.negative != right.negative:
            return first, second
    return None


def _implementation_question(requirement: Requirement) -> str | None:
    choices = {
        question for span in requirement.evidence if standalone_implementation_choice(span.quote)
        for pattern, question in IMPLEMENTATION_QUESTIONS if re.search(pattern, span.quote, re.I)
    }
    return next(iter(choices)) if len(choices) == 1 else None


def _question_text(requirement: Requirement, options: tuple[Evidence, Evidence] | None) -> str:
    key = requirement.id.removeprefix(SLOT_PREFIX) if requirement.id.startswith(SLOT_PREFIX) else ""
    rule = DECISIONS.get(key)
    conflict = any(reason in requirement.reason for reason in CONFLICT_REASONS)
    quotes = list(dict.fromkeys(span.quote for span in requirement.evidence))
    if conflict and requirement.category == Category.FUNCTIONAL_FEATURES:
        pair = [span.quote for span in options] if options else []
        if not pair:
            # Preserve textual review even when an explicit choice would lack full source context.
            for first, second in combinations(quotes, 2):
                left, right = instruction(first), instruction(second)
                if left and right and left.scope == right.scope and left.negative != right.negative:
                    pair = [first, second]
                    break
            if not pair and len(quotes) == 2 and any(instruction(quote) is None for quote in quotes):
                pair = quotes
        if pair and all(len(quote) <= 180 for quote in pair):
            first, second = (" ".join(quote.split()) for quote in pair)
            return f'We found two conflicting instructions. “{first}” and “{second}” both appear in what you shared. Which should we follow?'
    if conflict and options and (requirement.id.startswith("extracted:") or requirement.category == Category.CONSTRAINTS_INTEGRATIONS):
        first, second = (" ".join(span.quote.split()) for span in options)
        if max(len(first), len(second)) <= 180:
            return f'Which instruction should we follow? “{first}” or “{second}”'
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


def _follow_up(item: Requirement, text: str) -> str:
    if item.category == Category.TIMELINE:
        return "What exact delivery date should we plan for? Please include the day, month, and year."
    if item.category == Category.BUDGET:
        return "What amount and currency should we plan for? Is it a target or a spending limit?"
    if item.id == "decision:payment_provider":
        return "Which payment service should the team connect? If it’s undecided, you can leave this open."
    if item.category == Category.FUNCTIONAL_FEATURES:
        return "What should people be able to do here, and when should it be available?"
    if item.facet == "quality":
        return "What result should the team measure to check that this works well enough?"
    if item.facet == "dependency":
        return "What needs to happen first, and who can tell the team when it’s ready?"
    if item.category == Category.ACCEPTANCE_CRITERIA:
        return "What would someone need to see happen before they agree the work is done?"
    return text


def generate_clarification_questions(
    requirements: Sequence[Requirement], clarifications: Sequence[Clarification] = (), sources: Sequence[Source] = (),
) -> tuple[Question, ...]:
    """Return one question per unresolved decision, with blockers first."""
    unresolved = sorted(
        (item for item in requirements if item.status != RequirementStatus.CONFIRMED),
        key=lambda item: (not item.critical, CATEGORY_ORDER[item.category], item.id),
    )
    questions = []
    seen_ids = set()
    seen_text = set()
    answered = {answer.requirement_id for answer in clarifications}
    source_index = index_sources(sources)
    for item in unresolved:
        if item.id in seen_ids:
            continue
        options = conflict_options(item, source_index)
        text = _question_text(item, options)
        follow_up = item.id in answered
        if follow_up and not any(reason in item.reason for reason in CONFLICT_REASONS):
            text = _follow_up(item, text)
        if text.casefold() in seen_text:
            text = f'{text} This is about “{" ".join(item.requirement.split())[:100]}”.'
        questions.append(Question(
            id=f"question:{item.id}", requirement_id=item.id, text=text,
            priority=Priority.CRITICAL if item.critical else Priority.NORMAL,
            conflict_evidence=options, follow_up=follow_up,
        ))
        seen_ids.add(item.id)
        seen_text.add(text.casefold())
    return tuple(questions)
