"""Recognize a small set of explicit source clauses without reusing model wording."""

import re

from ..config.decision_rules import CONTENT_MATERIAL
from .ambiguity_detector import CALENDAR_DATE, deadline_values
from .evidence_validator import CLAUSE_BREAK

CONDITIONAL = re.compile(r"\b(?:if|unless|whether|depending|provided that|subject to)\b", re.I)
CONTENT_ACTOR = r"(?:(?:the |our )?(?:client|customer|owner|developer|team|marketing team)|I|we)\b"

ASSERTIONS = {
    "deliverables": re.compile(
        r"^(?:build|create|develop)\s+(?:a|an|the)\s+[^.!?;]{0,100}\b"
        r"(?:website|web site|online store|mobile app|web app|dashboard|portal)\b", re.I,
    ),
    "core_functionality": re.compile(
        r"^(?:users?|customers?|shoppers?|members?|approvers?|admins?|students?)\s+"
        r"(?:must|can|should be able to|need to)\s+(?:search|filter|export|approve|track|book|"
        r"upload|download|register|manage|view|edit|submit|authorize)\b", re.I,
    ),
    "payment_functionality": re.compile(
        r"^(?:(?:(?:the (?:site|app|store)|we)\s+)?(?:(?:must|will)\s+)?(?:accept|support|enable|allow|take|process|offer)\s+"
        r"(?:(?:online|card|credit card|debit card)\s+){0,2}payments?\b|"
        r"(?:customers?|shoppers?|users?)\s+(?:must(?: be able to)?|can|should be able to)\s+pay\s+(?:online|by card)\b|"
        r"(?:online|card) payments?\s+(?:is|are)\s+required\b)", re.I,
    ),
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
    if (rule is None or passage.endswith("?") or CONDITIONAL.search(passage)
            or CLAUSE_BREAK.search(passage) or not rule.search(passage)):
        return False
    return key != "delivery_deadline" or any(year for year, _, _ in deadline_values(passage))
