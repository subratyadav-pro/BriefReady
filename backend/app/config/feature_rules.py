"""Source cues for capabilities and implementation choices in existing SRS categories."""

import re

CAPABILITY_CUE = (
    r"\b(?:log[ -]?in|sign[ -]?in|authenticate|notifications?|notify|alerts?|"
    r"(?:store|save|retain|persist)\s+[^.!?;]{1,45}\b(?:records|data|history)|"
    r"reports?|reporting)\b"
)
MOBILE_DELIVERABLE = re.compile(
    r"^(?:build|create|develop)\s+(?:a|an|the)\s+[^.!?;]{0,60}\bmobile\s+(?:app|application)\b", re.I,
)
FEATURE_ACTION = re.compile(
    r"^(?:log[ -]?in|sign[ -]?in|authenticate|notify|"
    r"(?:send|deliver)\s+[^.!?;]{0,45}\b(?:alerts?|notifications?)|"
    r"(?:store|save|retain|persist)\s+[^.!?;]{1,60}\b(?:records|data|history)|"
    r"(?:generate|view|export|download)\s+[^.!?;]{0,45}\breports?)\b", re.I,
)
OTHER_ACTION = re.compile(
    r"^(?:search|filter|upload|download|approve|track|book|register|manage|view|edit|"
    r"submit|authorize|archive|export)\s+\S", re.I,
)
COMMITMENT_PREFIX = re.compile(
    r"^(?:(?:[\w -]{1,60}?)\s+(?:must|shall|will|can|need(?:s)? to|should be able to)\s+"
    r"(?:be able to\s+)?|require\s+[\w -]{1,60}?\s+to\s+)", re.I,
)
PAYMENT_ASSERTION = re.compile(
    r"^(?:(?:(?:the (?:site|app|store|checkout)|we)\s+)?(?:(?:must|will)\s+)?"
    r"(?:accept|support|enable|allow|take|process|offer)\s+"
    r"(?:(?:online|card|credit card|debit card)\s+){0,2}payments?\b|"
    r"(?:customers?|shoppers?|users?)\s+(?:must(?: be able to)?|can|should be able to)\s+pay\s+(?:online|by card)\b|"
    r"(?:online|card) payments?\s+(?:is|are)\s+required\b|"
    r"payments?\s+must support\s+(?:UPI|(?:credit |debit )?cards?)\b)", re.I,
)
CONDITIONAL_PREFIX = re.compile(r"^(?:if|unless|provided that|subject to)\b[^,;]{1,180},\s*", re.I)
NONCOMMITTAL_PREFIX = re.compile(r"^(?:maybe|perhaps|possibly)\s+", re.I)
TENTATIVE_MODAL = re.compile(r"^[\w -]{1,60}?\s+(?:might|could|may)\s+", re.I)
PAYMENT_IMPLEMENTATION = r"(?:payment|checkout)\s+(?:provider|gateway|processor|service)"
IMPLEMENTATION_SUBJECT = (
    r"(?:(?:authentication|login|log[ -]in|sign[ -]in)\s+(?:method|mechanism|provider|service)|"
    r"notification\s+(?:delivery\s+)?(?:service|provider|channel|method)|"
    r"(?:mobile|target)\s+platform|database(?:\s+(?:engine|choice|selection))?|"
    r"(?:export|report|file)\s+format|(?:frontend|backend)\s+framework)"
)
OPEN_CHOICE = (
    r"(?:(?:is|remains)\s+)?(?:TBD|pending|(?:still\s+)?undecided|"
    r"not\s+(?:yet\s+)?(?:chosen|decided|selected|specified)|"
    r"(?:yet\s+)?to be (?:determined|confirmed|decided|selected)|will be decided later)"
)
OPEN_IMPLEMENTATION_CLAUSE = rf"(?:the\s+)?(?:{IMPLEMENTATION_SUBJECT}|{PAYMENT_IMPLEMENTATION})\s+{OPEN_CHOICE}\b"
OPEN_IMPLEMENTATION = re.compile(rf"^{OPEN_IMPLEMENTATION_CLAUSE}", re.I)
IMPLEMENTATION_CUE = rf"\b{IMPLEMENTATION_SUBJECT}\b"
FEATURE_CONDITION = re.compile(
    r"\b(?:if|unless|whether|depending|provided that|subject to|pending approval|only after)\b", re.I,
)


def feature_directive(text: str) -> bool:
    """Recognize direct source wording in the supported capability families."""
    return bool(FEATURE_ACTION.match(COMMITMENT_PREFIX.sub("", text, count=1)))


def bare_capability(text: str) -> bool:
    """Recognize a standalone action or an imperative joined to another action."""
    return bool(FEATURE_ACTION.match(text) or OTHER_ACTION.match(text))


def functional_decision(text: str) -> str | None:
    """Use the main action for routing and keep its qualifiers in the quote."""
    text = CONDITIONAL_PREFIX.sub("", text, count=1)
    if PAYMENT_ASSERTION.match(text):
        return "payment_functionality"
    action = COMMITMENT_PREFIX.sub("", text, count=1)
    action = TENTATIVE_MODAL.sub("", NONCOMMITTAL_PREFIX.sub("", action, count=1), count=1)
    action = re.sub(r"^(?:not|never|do not)\s+", "", action, flags=re.I)
    if bare_capability(action):
        return "core_functionality"
    return None


def standalone_implementation_choice(text: str) -> bool:
    """Exclude clauses that also contain conditions or another instruction."""
    return bool(OPEN_IMPLEMENTATION.fullmatch(text.strip().rstrip(".!?")))
