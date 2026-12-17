"""Separate software operations and their data from commitments about the project."""

import re

from ..config.feature_rules import CONDITIONAL_PREFIX


OPERATION = re.compile(
    r"^(?:(?:[\w' -]{1,70}?)\s+(?:must|shall|can|should|will|needs? to)\s+(?:be able to\s+)?)?"
    r"(?:(?:not|never|do not)\s+)?"
    r"(?P<action>export|import|store|record|capture|display|show|list|track|validate|"
    r"save|generate|approve|include|collect|enter|edit)\s+(?P<object>\S.*)",
    re.I | re.S,
)
DATA_ENTITY = re.compile(
    r"\b(?:fields?|columns?|rows?|records?|reports?|invoices?|transactions?|orders?|"
    r"employees?|users?|customers?|products?|parcels?|database|spreadsheet|forms?|"
    r"dashboard|accounts?|inventory|deliver(?:y|ies) status|metadata|logs?)\b", re.I,
)
DATA_ARTIFACT = re.compile(r"\b(?:report|spreadsheet|database|form|dashboard|schema|application|software|system)\b", re.I)
BARE_DATA_LABEL = re.compile(
    r"^(?:data |export |report |database |input |form )?(?:fields?|columns?|schema)"
    r"(?:\s*:|\s+(?:named|called|labelled|labeled)\b)", re.I,
)
FIELD_DESCRIPTION = re.compile(r"\b(?:field|column)\s+(?:named|called|labelled|labeled|for)\b", re.I)
APPLICATION_DESCRIPTION = re.compile(
    r"^(?:the )?(?:application|app|software|system|form|dashboard|report)\s+"
    r"(?:displays|shows|stores|records|lists|tracks|exports)\s+\S", re.I,
)
FIELD_TYPE = re.compile(
    r"\b(?:field|column)\s+is\s+(?:a|an)\s+(?:text|date|number|numeric|boolean|read-only)\s+(?:field|column)\b",
    re.I,
)


def application_data_passage(text: str) -> bool:
    """Require a data operation and affected data, or an explicit schema declaration."""
    text = text.strip().lstrip("-*• ")
    text = CONDITIONAL_PREFIX.sub("", text, count=1)
    if BARE_DATA_LABEL.match(text) or APPLICATION_DESCRIPTION.match(text) or FIELD_TYPE.search(text):
        return True
    match = OPERATION.match(text)
    if not match:
        return False
    action = match["action"].casefold()
    subject = text[:match.start("action")]
    target = match["object"]
    if action == "include":
        return bool(DATA_ARTIFACT.search(subject) or FIELD_DESCRIPTION.search(target))
    return bool(DATA_ENTITY.search(target) or DATA_ARTIFACT.search(subject))
