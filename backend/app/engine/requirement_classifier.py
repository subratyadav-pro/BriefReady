"""Turn provisional extraction candidates into SRS requirements."""

import re
from collections.abc import Sequence

from ..config.categories import Category
from ..config.feature_rules import FEATURE_CONDITION, MOBILE_DELIVERABLE
from ..schemas.analysis import Clarification, Origin, Requirement, RequirementStatus, ReviewStatus, Source
from ..schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate
from .ambiguity_detector import NEGATION, assess_ambiguity, database_exclusion, database_value
from .conflict_reconciliation import opposing_source_quotes
from .evidence_validator import (
    decision_passages, enclosing_clause, index_sources, quoted_action_clause, shared_condition_quotes, validate_evidence,
)
from .payment_decisions import conflicting_payment_evidence
from .requirement_metadata import explicit_priority, requirement_facet

TOKEN = re.compile(r"\d+(?:[.,:/-]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?|[<>=$\u20b9\u20ac\u00a3\u2264\u2265]", re.UNICODE)
QUALIFIER = re.compile(r"\b(?:unless|except|only if|subject to|alternative|example)\b", re.IGNORECASE)

DIRECT_SUPPORT_REASON = "The supplied evidence does not directly establish this statement."
OPPOSITE_STATEMENT_REASON = "Another source passage expresses the opposite requirement."


def _words(text: str) -> str:
    return " ".join(TOKEN.findall(text.casefold()))


def _contains(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def _opposite_statements(statement: str, sources: Sequence[Source]) -> list[CandidateQuote]:
    negative = bool(NEGATION.search(statement))
    proposition = _words(NEGATION.sub("", statement)).removeprefix("do ")
    if len(proposition.split()) < 2:
        return []
    return [
        CandidateQuote(source_id=source.source_id, quote=clause.strip())
        for source in sources
        for start, end in decision_passages(source.text)
        for clause in (source.text[start:end],)
        if bool(NEGATION.search(clause)) != negative
        and _contains(_words(NEGATION.sub("", clause)), proposition)
    ]


def _opposing_database_quotes(statement: str, sources: Sequence[Source]) -> list[CandidateQuote]:
    text = statement.strip()
    selected, excluded = database_value(text), database_exclusion(text)
    if not (selected or excluded):
        return []
    opposing = database_exclusion if selected else database_value
    value = selected or excluded
    return [
        CandidateQuote(source_id=source.source_id, quote=quote)
        for source in sources for start, end in decision_passages(source.text)
        if opposing(quote := source.text[start:end].strip()) == value
    ]


def classify_candidate(
    candidate: RequirementCandidate,
    sources: Sequence[Source],
    *,
    requirement_id: str,
    clarifications: Sequence[Clarification] = (),
    critical: bool = False,
    review_status: ReviewStatus = ReviewStatus.PENDING,
) -> Requirement:
    """Classify using direct evidence and conservative, explainable checks."""
    source_index = index_sources(sources)
    evidence = validate_evidence(candidate.evidence, source_index)
    clarification_links = {answer.source_id: answer.requirement_id for answer in clarifications}
    linked_sources = frozenset(identifier for identifier, target in clarification_links.items() if target == requirement_id)
    assessment = assess_ambiguity(candidate, evidence, source_index, linked_sources)
    reasons = list(assessment.issues)
    statement = _words(candidate.statement)
    negative = bool(NEGATION.search(candidate.statement))
    facet = requirement_facet(candidate.statement) if candidate.category == Category.CONSTRAINTS_INTEGRATIONS else None

    if not any(
        len(statement.split()) >= 2
        and _contains(_words(span.quote), statement)
        and bool(NEGATION.search(clause)) == negative
        and (not QUALIFIER.search(clause) or QUALIFIER.search(candidate.statement))
        for span in evidence
        for clause in (quoted_action_clause(source_index[span.source_id], span),)
    ):
        reasons.append(DIRECT_SUPPORT_REASON)
    if candidate.basis == CandidateBasis.INFERRED:
        reasons.append("The candidate is an inferred possibility requiring clarification.")
    if facet or candidate.category == Category.FUNCTIONAL_FEATURES or (
        candidate.category == Category.DELIVERABLES and MOBILE_DELIVERABLE.match(candidate.statement)
    ):
        if any(FEATURE_CONDITION.search(enclosing_clause(source_index[span.source_id], span)) for span in evidence):
            reasons.append("The requirement depends on a condition that is still open.")
    payment_conflict = []
    if requirement_id == "decision:payment_functionality":
        payment_conflict = conflicting_payment_evidence([
            source for source in sources if clarification_links.get(source.source_id, requirement_id) == requirement_id
        ])
    opposite = payment_conflict
    if not opposite and candidate.category == Category.FUNCTIONAL_FEATURES:
        opposite = opposing_source_quotes(candidate, evidence, source_index, clarification_links)
    elif candidate.category == Category.CONSTRAINTS_INTEGRATIONS:
        opposite = _opposing_database_quotes(
            candidate.statement, [source for source in sources
                                  if clarification_links.get(source.source_id, requirement_id) == requirement_id],
        )
    shared_conditions = []
    if candidate.category == Category.FUNCTIONAL_FEATURES:
        shared_conditions = [
            quote for span in evidence for quote in shared_condition_quotes(source_index[span.source_id], span)
        ]
    if opposite or shared_conditions:
        evidence = validate_evidence([*candidate.evidence, *opposite, *shared_conditions], source_index)
    if not assessment.conflicting and (opposite or (
        candidate.category != Category.FUNCTIONAL_FEATURES and _opposite_statements(candidate.statement, sources)
    )):
        reasons.append(OPPOSITE_STATEMENT_REASON)

    item = Requirement(
        id=requirement_id,
        category=candidate.category,
        requirement=candidate.statement,
        status=RequirementStatus.UNCLEAR if reasons else RequirementStatus.CONFIRMED,
        evidence=evidence,
        reason=" ".join(reasons) or "A direct source statement supports this specific requirement.",
        critical=critical,
        review_status=review_status,
        origin=Origin.EXTRACTED,
        facet=facet if DIRECT_SUPPORT_REASON not in reasons else None,
    )
    return item.model_copy(update={"scope_priority": explicit_priority(item, source_index)})


def classify_missing_decision(
    *, requirement_id: str, category: Category, decision: str, reason: str,
    critical: bool = False, review_status: ReviewStatus = ReviewStatus.PENDING,
) -> Requirement:
    """Represent a caller-identified applicable decision absent from the sources."""
    return Requirement(
        id=requirement_id,
        category=category,
        requirement=decision,
        status=RequirementStatus.MISSING,
        evidence=[],
        reason=reason,
        critical=critical,
        review_status=review_status,
        origin=Origin.GAP,
    )
