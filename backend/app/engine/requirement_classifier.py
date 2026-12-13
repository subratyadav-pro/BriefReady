"""Turn provisional extraction candidates into SRS requirements."""

import re
from collections.abc import Sequence

from ..config.categories import Category
from ..config.feature_rules import FEATURE_CONDITION, MOBILE_DELIVERABLE
from ..schemas.analysis import Clarification, Origin, Requirement, RequirementStatus, ReviewStatus, Source
from ..schemas.extraction import CandidateBasis, RequirementCandidate
from .ambiguity_detector import NEGATION, assess_ambiguity
from .evidence_validator import decision_passages, enclosing_clause, index_sources, validate_evidence
from .payment_decisions import conflicting_payment_evidence

TOKEN = re.compile(r"\d+(?:[.,:/-]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?|[<>=$\u20b9\u20ac\u00a3\u2264\u2265]", re.UNICODE)
QUALIFIER = re.compile(r"\b(?:unless|except|only if|subject to|alternative|example)\b", re.IGNORECASE)

DIRECT_SUPPORT_REASON = "The supplied evidence does not directly establish this statement."
OPPOSITE_STATEMENT_REASON = "Another source passage expresses the opposite requirement."


def _words(text: str) -> str:
    return " ".join(TOKEN.findall(text.casefold()))


def _contains(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def _has_opposite_statement(statement: str, sources: Sequence[Source]) -> bool:
    negative = bool(NEGATION.search(statement))
    proposition = _words(NEGATION.sub("", statement)).removeprefix("do ")
    if len(proposition.split()) < 2:
        return False
    return any(
        bool(NEGATION.search(clause)) != negative
        and _contains(_words(NEGATION.sub("", clause)), proposition)
        for source in sources
        for start, end in decision_passages(source.text)
        for clause in (source.text[start:end],)
    )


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
    linked_sources = frozenset(
        answer.source_id for answer in clarifications if answer.requirement_id == requirement_id
    )
    assessment = assess_ambiguity(candidate, evidence, source_index, linked_sources)
    reasons = list(assessment.issues)
    statement = _words(candidate.statement)
    negative = bool(NEGATION.search(candidate.statement))

    if not any(
        len(statement.split()) >= 2
        and _contains(_words(span.quote), statement)
        and bool(NEGATION.search(clause)) == negative
        and (not QUALIFIER.search(clause) or QUALIFIER.search(candidate.statement))
        for span in evidence
        for clause in (enclosing_clause(source_index[span.source_id], span),)
    ):
        reasons.append(DIRECT_SUPPORT_REASON)
    if candidate.basis == CandidateBasis.INFERRED:
        reasons.append("The candidate is an inferred possibility requiring clarification.")
    if candidate.category == Category.FUNCTIONAL_FEATURES or (
        candidate.category == Category.DELIVERABLES and MOBILE_DELIVERABLE.match(candidate.statement)
    ):
        if any(FEATURE_CONDITION.search(enclosing_clause(source_index[span.source_id], span)) for span in evidence):
            reasons.append("The requirement depends on a condition that is still open.")
    payment_conflict = []
    if requirement_id == "decision:payment_functionality":
        payment_conflict = conflicting_payment_evidence(sources)
    if payment_conflict:
        evidence = validate_evidence([*candidate.evidence, *payment_conflict], source_index)
    if not assessment.conflicting and (payment_conflict or _has_opposite_statement(candidate.statement, sources)):
        reasons.append(OPPOSITE_STATEMENT_REASON)

    return Requirement(
        id=requirement_id,
        category=candidate.category,
        requirement=candidate.statement,
        status=RequirementStatus.UNCLEAR if reasons else RequirementStatus.CONFIRMED,
        evidence=evidence,
        reason=" ".join(reasons) or "A direct source statement supports this specific requirement.",
        critical=critical,
        review_status=review_status,
        origin=Origin.EXTRACTED,
    )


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
