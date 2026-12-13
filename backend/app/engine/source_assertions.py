"""Recognize a small set of explicit source clauses without reusing model wording."""

import re
from collections.abc import Sequence

from ..config.decision_rules import CONTENT_MATERIAL
from ..config.feature_rules import FEATURE_CONDITION, MOBILE_DELIVERABLE, PAYMENT_ASSERTION, feature_directive
from .ambiguity_detector import CALENDAR_DATE, NEGATION, TENTATIVE, deadline_values
from .evidence_validator import CLAUSE_BREAK

CONTENT_ACTOR = r"(?:(?:the |our )?(?:client|customer|owner|developer|team|marketing team)|I|we)\b"

ASSERTIONS = {
    "deliverables": re.compile(
        r"^(?:build|create|develop)\s+(?:a|an|the)\s+[^.!?;]{0,100}\b"
        r"(?:website|web site|online store|mobile app(?:lication)?|web app|dashboard|portal)\b", re.I,
    ),
    "core_functionality": re.compile(
        r"^(?:users?|customers?|shoppers?|members?|approvers?|admins?|students?)\s+"
        r"(?:must|can|should be able to|need to)\s+(?:search|filter|export|approve|track|book|"
        r"upload|download|register|manage|view|edit|submit|authorize)\b", re.I,
    ),
    "payment_functionality": PAYMENT_ASSERTION,
    "delivery_deadline": re.compile(
        rf"^(?:deliver(?:y)? (?:by|on|before)|(?:the )?deadline is|launch (?:by|on)|ship by)\s+"
        rf"(?:{CALENDAR_DATE.pattern})[.!]?\s*$", re.I,
    ),
    "content_owner": re.compile(
        rf"^(?:{CONTENT_ACTOR}\s+(?:will|must)\s+(?:provide|supply|write)\s+{CONTENT_MATERIAL}|"
        rf"{CONTENT_MATERIAL}\s+(?:will|must) be (?:provided|supplied|written) by\s+{CONTENT_ACTOR})", re.I,
    ),
}


def explicit_source_assertion(key: str, passage: str) -> bool:
    rule = ASSERTIONS.get(key)
    if passage.endswith("?") or FEATURE_CONDITION.search(passage) or CLAUSE_BREAK.search(passage):
        return False
    if key == "core_functionality" and feature_directive(passage):
        return True
    if rule is None or not rule.search(passage):
        return False
    return key != "delivery_deadline" or any(year for year, _, _ in deadline_values(passage))


def independently_stated_capability(key: str | None, passage: str) -> bool:
    """An implementation flag cannot establish a capability on its own."""
    if passage.endswith("?") or any(pattern.search(passage) for pattern in (
        FEATURE_CONDITION, CLAUSE_BREAK, NEGATION, TENTATIVE,
    )):
        return False
    if key == "payment_functionality":
        return explicit_source_assertion(key, passage)
    if key == "deliverables":
        return bool(MOBILE_DELIVERABLE.match(passage))
    return key == "core_functionality" and feature_directive(passage)


DELIVERY_VERB = re.compile(r"^(?:build|create|develop)\s+", re.I)
ARTIFACT_END = re.compile(r"\b(?:website|web site|online store|mobile app(?:lication)?|web app|dashboard|portal)[.!]?\s*$", re.I)


def equivalent_deliverable(statement: str, passages: Sequence[str], *, artifact_only: bool = False) -> str | None:
    """Recognize a mislabeled artifact using the same source object and wording."""
    def artifact(text: str) -> str:
        return " ".join(DELIVERY_VERB.sub("", text.strip()).casefold().split()).rstrip(".!")

    if not DELIVERY_VERB.match(statement) or (artifact_only and not ARTIFACT_END.search(statement)):
        return None
    return next((passage for passage in passages if explicit_source_assertion("deliverables", passage)
                 and artifact(passage) == artifact(statement)), None)
