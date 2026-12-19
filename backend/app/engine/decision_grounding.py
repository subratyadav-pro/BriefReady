"""Ground routing and model ambiguity in the original client wording."""

from collections.abc import Mapping, Sequence
import re

from ..config.categories import Category
from ..config.feature_rules import COMMITMENT_PREFIX, FEATURE_CONDITION, functional_decision, standalone_implementation_choice
from ..schemas.analysis import Evidence, Source
from ..schemas.extraction import AmbiguityScope, CandidateQuote, RequirementCandidate
from .ambiguity_detector import NEGATION, TENTATIVE, VAGUE, budget_values, deadline_values, integration_choice, numeric_dimension
from .evidence_validator import decision_passages, enclosing_clause, validate_evidence
from .source_assertions import audited_commitment, corroborated_decision, independently_stated_capability

# Examine what the warning is about, regardless of the reported scope.
IMPLEMENTATION_DETAIL = re.compile(
    r"\b(?:provider|processor|gateway|service|vendor|method|mechanism|platform|"
    r"database|engine|format|encoding|file type|representation|credentials?)\b", re.I,
)
CAPABILITY_WARNING = re.compile(
    r"\b(?:whether|if|unless|optional|tentative|contradict\w*|conflict\w*|"
    r"who|when|how often|how many|which users|not required|not needed|not necessary|"
    r"may not|might not|may be excluded|prevent\w*)\b", re.I,
)
DETAIL_SUBJECTS = {
    "payment_functionality": re.compile(r"\b(?:payment|payments|checkout|processor|gateway|acquiring)\b", re.I),
    "deliverables": re.compile(r"\b(?:mobile|platform|operating system|devices?)\b", re.I),
    "core_functionality": re.compile(
        r"\b(?:authentication|login|log[ -]in|sign[ -]in|identity|credentials?|"
        r"notification|notifications|delivery|database|storage|persistence|export|reports?|file)\b", re.I,
    ),
}
ACTION_DETAIL = re.compile(
    r"\b(?:refunds?|partial payments?|minimum|maximum|limits?|approval|approve|guests?|"
    r"frequency|schedule|recipients?|audience|timing|expiry|expiration)\b", re.I,
)
FILE_TRANSFER = re.compile(r"^(upload|download|export)\s+\S", re.I)
OPEN_DETAILS = re.compile(
    r"^(?:the\s+)?(.+?)\s+(?:is|are|remains?)\s+(?:unspecified|undecided|not specified|not yet decided)\.?$", re.I,
)
RESTRICTED_TRANSFER = re.compile(r"\b(?:only|except|before|after|provided|until|when)\b", re.I)


def _separate_transfer_details(warning: str, passages: Sequence[str]) -> bool:
    """Recognize an open list of file handling details alongside a direct transfer instruction."""
    details = OPEN_DETAILS.fullmatch(warning.strip())
    if details is None:
        return False
    members = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", details[1], flags=re.I)
    for passage in passages:
        action = FILE_TRANSFER.match(COMMITMENT_PREFIX.sub("", passage, count=1))
        if action is None or any(pattern.search(passage) for pattern in (
            FEATURE_CONDITION, NEGATION, TENTATIVE, VAGUE, RESTRICTED_TRANSFER,
        )):
            continue
        verb = action[1]
        implementation = re.compile(
            rf"(?:file (?:format|type)s?|(?:(?:{verb}|file)\s+)?destination|"
            rf"(?:user|{verb}) roles?(?: (?:allowed|permitted|authorized) to {verb}(?: [\w-]+){{0,12}})?)", re.I,
        )
        if all(implementation.fullmatch(detail.strip()) for detail in members):
            return True
    return False


def independently_routed_action(statement: str, passages: Sequence[str]) -> str | None:
    """Prefer a supported main action over keyword overlap or model category."""
    key = functional_decision(statement.strip())
    if key and any(functional_decision(text) == key for text in passages):
        return key
    return None


def _separate_conflict_scopes(
    candidate: RequirementCandidate, evidence: Sequence[Evidence], sources: Mapping[str, Source],
) -> list[RequirementCandidate]:
    """Separate exact instructions when their documented scopes rule out opposition."""
    if candidate.category not in (Category.TIMELINE, Category.BUDGET, Category.CONSTRAINTS_INTEGRATIONS):
        return [candidate]
    if len(evidence) < 2 or candidate.statement.strip() not in {span.quote.strip() for span in evidence}:
        return [candidate]
    grouped: dict[str, list[CandidateQuote]] = {}
    for span in evidence:
        text = span.quote.strip()
        if text != enclosing_clause(sources[span.source_id], span).strip().lstrip("-*• "):
            return [candidate]
        if candidate.category == Category.CONSTRAINTS_INTEGRATIONS:
            choice = integration_choice(text)
            if not choice:
                return [candidate]
            scope = choice[0]
        else:
            values = deadline_values(text) if candidate.category == Category.TIMELINE else budget_values(text)
            scope = numeric_dimension(candidate.category, text)
            if not values or scope == "policy":
                return [candidate]
        citation = CandidateQuote(source_id=span.source_id, quote=span.quote)
        citation._span = (span.start, span.end)
        grouped.setdefault(scope, []).append(citation)
    if len(grouped) == 1:
        return [candidate]
    return [candidate.model_copy(update={"statement": spans[0].quote, "evidence": spans,
                                         "potential_conflict": candidate.potential_conflict if len(spans) > 1 else None})
            for spans in grouped.values()]


def atomic_candidates(
    candidate: RequirementCandidate, evidence: Sequence[Evidence], sources: Mapping[str, Source],
) -> list[RequirementCandidate]:
    """Separate an exact combined quote when it contains two distinct actions."""
    if candidate.potential_conflict:
        return _separate_conflict_scopes(candidate, evidence, sources)
    statement = candidate.statement.strip()
    exact_combined = [span for span in evidence if statement == span.quote.strip()]
    if exact_combined:
        span = exact_combined[0]
        source = sources[span.source_id]
        quotes = []
        for left, right in decision_passages(source.text):
            if span.start <= left < right <= span.end:
                wording = source.text[left:right]
                left += len(wording) - len(wording.lstrip())
                right -= len(wording) - len(wording.rstrip())
                quote = CandidateQuote(source_id=span.source_id, quote=wording.strip())
                quote._span = (left, right)
                quotes.append(quote)
    else:
        quotes = [quote for quote in candidate.evidence if quote.quote in statement]
        if len(quotes) < 2 or " ".join(" ".join(q.quote.split()) for q in quotes) != " ".join(statement.split()):
            return [candidate]
    if len(quotes) < 2:
        return [candidate]
    if exact_combined and not (candidate.ambiguity or candidate.ambiguity_scope):
        categories = []
        for quote in quotes:
            if commitment := audited_commitment(quote.quote):
                categories.append(commitment.category)
            elif routed := corroborated_decision(quote.quote, [quote.quote]):
                categories.append(routed[0])
            elif functional_decision(quote.quote):
                categories.append(Category.FUNCTIONAL_FEATURES)
            else:
                break
        if len(categories) == len(quotes) and len(set(categories)) > 1:
            return [candidate.model_copy(update={"category": category, "statement": quote.quote, "evidence": [quote]})
                    for quote, category in zip(quotes, categories, strict=True)]
    if any(not functional_decision(quote.quote) for quote in quotes):
        return [candidate]

    # Keep warnings on every part unless the source isolates the uncertainty to
    # a particular action. Exact source conditions are checked again afterwards.
    warned = set()
    if candidate.ambiguity or candidate.ambiguity_scope:
        warning_words = set(re.findall(r"\w+", (candidate.ambiguity or "").casefold())) - {
            "a", "an", "the", "is", "are", "and", "if", "must", "can", "should", "will", "not",
        }
        mentioned = set()
        for quote in quotes:
            if warning_words.intersection(re.findall(r"\w+", quote.quote.casefold())):
                mentioned.add(quote.quote)
            if any(pattern.search(enclosing_clause(sources[span.source_id], span))
                   for span in validate_evidence([quote], sources)
                   for pattern in (FEATURE_CONDITION, TENTATIVE, VAGUE)):
                warned.add(quote.quote)
        if not mentioned or not mentioned <= warned:
            warned.clear()
    return [
        candidate.model_copy(update={
            "category": Category.FUNCTIONAL_FEATURES, "statement": quote.quote, "evidence": [quote],
            "ambiguity": candidate.ambiguity if not warned or quote.quote in warned else None,
            "ambiguity_scope": candidate.ambiguity_scope if not warned or quote.quote in warned else None,
        })
        for quote in quotes
    ]


def implementation_only_warning(
    candidate: RequirementCandidate, key: str | None, passages: Sequence[str], source_passages: Sequence[str],
) -> bool:
    """An independent source commitment and an implementation-oriented warning are both required."""
    warning = candidate.ambiguity or ""
    subject = DETAIL_SUBJECTS.get(key)
    if subject is None or CAPABILITY_WARNING.search(warning) or ACTION_DETAIL.search(warning):
        return False
    if key == "core_functionality" and not candidate.potential_conflict and _separate_transfer_details(warning, passages):
        return True
    if not any(independently_stated_capability(key, passage) for passage in passages):
        return False
    # A mislabelled or omitted scope needs positive evidence about the warning's subject.
    if candidate.ambiguity_scope != AmbiguityScope.IMPLEMENTATION:
        return bool(IMPLEMENTATION_DETAIL.search(warning) and subject.search(warning))
    # A stated implementation scope can describe the method elliptically.
    return bool(IMPLEMENTATION_DETAIL.search(warning) or subject.search(warning) or any(
        standalone_implementation_choice(passage) and subject.search(passage) for passage in source_passages
    ))
