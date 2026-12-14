"""Conservative checks over provisional model assessments and exact evidence."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..config.categories import Category
from ..config.feature_rules import FEATURE_CONDITION, OPEN_IMPLEMENTATION, bare_capability
from ..schemas.analysis import Evidence, Source, SourceKind
from ..schemas.extraction import RequirementCandidate
from .conflict_reconciliation import UNVERIFIED_CONFLICT_WARNING
from .evidence_validator import CLAUSE_BREAK, enclosing_clause

VAGUE = re.compile(
    r"\b(?:ASAP|soon|whenever|sometime|modern|user[- ]friendly|intuitive|affordable|"
    r"reasonable|scalable|fast|flexible|TBD|to be determined|as needed|later|"
    r"not yet decided|approximately|roughly|around)\b", re.IGNORECASE,
)
INCOMPLETE = re.compile(
    r"\b(?:details pending|specifications pending|provider unspecified|to be confirmed|details to follow|"
    r"we(?:'ll| will) decide|not specified|still undecided|subject to approval)\b", re.IGNORECASE,
)
TENTATIVE = re.compile(r"\b(?:maybe|might|could|possibly|whether|optional|if possible|if feasible|if approved|consider)\b", re.IGNORECASE)
TIMELINE_LABEL = re.compile(r"\b(?:deliver(?:y)?|deadline|launch|go live|ship)\b", re.IGNORECASE)
BUDGET_LABEL = re.compile(r"\b(?:total budget|project budget|budget|spending cap|budget cap)\b", re.IGNORECASE)
NEGATION = re.compile(
    r"\b(?:no|never|not|without|exclude[sd]?|prohibit(?:ed|s)?)\b|n['’]t\b", re.IGNORECASE,
)
COORDINATED_SUFFIX = re.compile(r"(?:,\s*(?:and\s+)?|\s+and\s+)$", re.I)
SHARED_QUALIFIER = re.compile(r"\b(?:only|except|before|after|when|until|either|neither|without)\b", re.I)
DEVICE_CAPABILITY = re.compile(
    r"(?:work|run|operate|function|display) on (?:mobile phones?|phones?|smartphones?|tablets?|mobile devices?|small screens?)|be responsive",
    re.I,
)
SUPERSEDES = re.compile(
    r"^\s*(?:correction\b|(?:please\s+)?(?:replace|supersede|disregard|ignore)\b.*\b"
    r"(?:previous|prior|earlier|old|original)\b)", re.IGNORECASE,
)
MONTHS = (
    "january february march april may june july august september october november december"
).split()
MONTH_NUMBERS = {name: index for index, name in enumerate(MONTHS, 1)}
MONTH = "|".join(MONTHS)
CALENDAR_DATE = re.compile(
    rf"\b(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})|"
    rf"(?P<month>{MONTH})\s+(?P<day>\d{{1,2}})(?:,?\s+(?P<year>\d{{4}}))?|"
    rf"(?P<day_first>\d{{1,2}})\s+(?P<month_second>{MONTH})(?:\s+(?P<year_second>\d{{4}}))?)\b",
    re.IGNORECASE,
)
MONEY = re.compile(
    r"(?<!\w)(?P<currency>USD|INR|EUR|GBP|CAD|AUD|\$|\u20b9|\u20ac|\u00a3)\s*"
    r"(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?P<scale>k|m)?\b",
    re.IGNORECASE,
)
CURRENCIES = {"\u20b9": "INR", "\u20ac": "EUR", "\u00a3": "GBP"}
SCALES = {"k": 1_000, "m": 1_000_000}
NAMED_MILESTONE = re.compile(r"^(?P<name>[\w /-]{3,90}?)\s+(?:deadline|date)\s*:", re.I)
FINAL_MILESTONE = re.compile(r"\b(?:final|delivery|launch|go.live)\b", re.I)
INSTALLMENT = re.compile(r"^\s*(?:before|after|upon|on)\s+\S", re.I)
BUDGET_POLICY = re.compile(r"\b(?:excluded from the (?:\w+ )?budget|without written (?:\w+ )?approval)\b", re.I)
FIXED_DEADLINE_POLICY = re.compile(r"\b(?:final )?(?:delivery |deployment )?deadline is fixed\b", re.I)


CONTRADICTION_REASON = "The available statements contain a potential unresolved contradiction."
ANSWER_RECONCILIATION_REASON = "Different answers for this decision need reconciliation."


@dataclass(frozen=True)
class AmbiguityAssessment:
    issues: tuple[str, ...]
    conflicting: bool


def deadline_values(text: str) -> set[tuple[int, int, int]]:
    values = set()
    for match in CALENDAR_DATE.finditer(text):
        try:
            if iso := match["iso"]:
                day = date.fromisoformat(iso)
                values.add((day.year, day.month, day.day))
                continue
            year = int(match["year"] or match["year_second"] or 0)
            month = MONTH_NUMBERS[(match["month"] or match["month_second"]).lower()]
            day = int(match["day"] or match["day_first"])
            date(year or 2000, month, day)
            values.add((year, month, day))
        except ValueError:
            continue
    return values


def budget_values(text: str) -> set[tuple[str, Decimal]]:
    return {
        (CURRENCIES.get(currency, currency), Decimal(match["amount"].replace(",", "")) * scale)
        for match in MONEY.finditer(text)
        for currency in (match["currency"].upper(),)
        for scale in (SCALES.get((match["scale"] or "").lower(), 1),)
    }


def numeric_dimension(category: Category, text: str) -> str:
    """Distinguish named schedule events and payment terms from single-value slots."""
    text = text.strip().lstrip("-*• ")
    if category == Category.TIMELINE:
        if FIXED_DEADLINE_POLICY.search(text) and not deadline_values(text):
            return "policy"
        if milestone := NAMED_MILESTONE.match(text):
            name = " ".join(milestone["name"].casefold().split())
            if not FINAL_MILESTONE.search(name):
                return name
    if category == Category.BUDGET:
        if (amount := MONEY.match(text)) and INSTALLMENT.match(text[amount.end():]):
            return "installment " + " ".join(text[amount.end():].casefold().rstrip(".").split())
        if BUDGET_POLICY.search(text) and not budget_values(text):
            return "policy"
    return "primary"


def _value_conflict(values: set, category: Category) -> bool:
    if category == Category.BUDGET:
        return len(values) > 1
    # A date without a year is compatible with the same month/day in one explicit year.
    dates = {(month, day) for _, month, day in values}
    years = {year for year, _, _ in values if year}
    return len(dates) > 1 or len(years) > 1


def _decision_passages(
    sources: Mapping[str, Source], linked_source_ids: frozenset[str], label: re.Pattern,
    cited_clauses: set[tuple[str, str]],
):
    for source in sources.values():
        linked = source.source_id in linked_source_ids
        for clause in CLAUSE_BREAK.split(source.text):
            cited = (source.source_id, clause) in cited_clauses
            if cited or linked or (source.kind == SourceKind.ORIGINAL and label.search(clause)):
                yield source, clause


def assess_ambiguity(
    candidate: RequirementCandidate,
    evidence: Sequence[Evidence],
    sources: Mapping[str, Source],
    linked_source_ids: frozenset[str] = frozenset(),
) -> AmbiguityAssessment:
    clauses = [(span.source_id, enclosing_clause(sources[span.source_id], span)) for span in evidence]
    issues = []
    texts = [candidate.statement]
    for span, (_, clause) in zip(evidence, clauses, strict=True):
        quote = span.quote.strip().rstrip(".!")
        body = clause.strip().rstrip(".!")
        # A final coordinated action can be specific despite a vague sibling.
        # Preserve the entire passage whenever it may qualify that action.
        if (
            candidate.statement.strip().rstrip(".!") == quote
            and body.endswith(quote)
            and COORDINATED_SUFFIX.search(body[:-len(quote)])
            and (bare_capability(quote) or DEVICE_CAPABILITY.fullmatch(quote))
            and not any(rule.search(clause) for rule in (FEATURE_CONDITION, NEGATION, TENTATIVE, SHARED_QUALIFIER))
        ):
            texts.append(quote)
        else:
            texts.append(clause)
    if any(text.rstrip().endswith("?") for text in texts):
        issues.append("The source asks a question and does not state a decision.")
    if any(VAGUE.search(text) or TENTATIVE.search(text) for text in texts):
        issues.append("The requirement or its evidence uses vague or tentative wording.")
    if any(INCOMPLETE.search(text) or OPEN_IMPLEMENTATION.match(text.strip()) for text in texts):
        issues.append("The specification leaves a required detail undecided.")

    conflict = bool(candidate.potential_conflict)
    dimension = numeric_dimension(candidate.category, candidate.statement)
    if candidate.category in (Category.TIMELINE, Category.BUDGET) and dimension != "policy":
        is_timeline = candidate.category == Category.TIMELINE
        parse = deadline_values if is_timeline else budget_values
        label = TIMELINE_LABEL if is_timeline else BUDGET_LABEL
        decision = "deadline" if is_timeline else "budget"
        proposed = parse(candidate.statement)
        cited = set().union(*(parse(clause) for _, clause in clauses))
        # Month/day without a year is insufficient for a calendar commitment.
        specific_date = not is_timeline or any(value[0] for value in proposed)
        if not proposed or not cited or not specific_date:
            issues.append(f"A specific {decision} is required.")
        if not is_timeline and any(
            re.search(r"\b(?:between|range|estimate)\b|\d\s*(?:-|\u2013|\u2014|to)\s*[$\u20b9\u20ac\u00a3]?\d",
                      text, re.IGNORECASE) for text in texts
        ):
            issues.append("Clarify whether the budget is a target, range, or hard cap.")
        values = set()
        corrected = False
        for source, clause in _decision_passages(sources, linked_source_ids, label, set(clauses)):
            if numeric_dimension(candidate.category, clause) != dimension:
                continue
            observed = parse(clause)
            if not observed:
                continue
            if (
                source.kind == SourceKind.CLARIFICATION
                and (source.source_id in linked_source_ids or label.search(clause))
                and SUPERSEDES.search(clause)
                and not (NEGATION.search(clause) or TENTATIVE.search(clause))
                and len(observed) == 1
            ):
                values.clear()
                corrected = observed <= proposed and any(
                    identifier == source.source_id and observed <= parse(text)
                    for identifier, text in clauses
                )
            values.update(observed)
        if corrected:
            conflict = False
        if _value_conflict(values, candidate.category) or (values and not proposed <= values):
            conflict = True

    elif candidate.category not in (Category.TIMELINE, Category.BUDGET):
        linked_answers = {
            tuple(source.text.casefold().split())
            for source in sources.values()
            if source.kind == SourceKind.CLARIFICATION and source.source_id in linked_source_ids
        }
        if len(linked_answers) > 1:
            issues.append(ANSWER_RECONCILIATION_REASON)

    if candidate.ambiguity == UNVERIFIED_CONFLICT_WARNING:
        issues.append(UNVERIFIED_CONFLICT_WARNING)
    elif candidate.ambiguity or candidate.ambiguity_scope:
        issues.append("The extraction flagged possible ambiguity that needs review.")
    if conflict:
        issues.append(CONTRADICTION_REASON)
    return AmbiguityAssessment(tuple(issues), conflict)
