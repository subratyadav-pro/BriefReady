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
PROJECT_CONTEXT = re.compile(
    r"\b(?:(?:project|development|implementation) (?:budget|cost|fee|deadline|payment|invoice)|"
    r"(?:delivery|deployment|launch) deadline|project delivery)\b", re.I,
)
DOMAIN_CHARGE = re.compile(
    r"\b(?:overdue|late|library|borrowing|booking|rental|parking|transaction|convenience|"
    r"cancellation)\s+(?:library\s+)?(?:fees?|fines?|charges?|penalt(?:y|ies))\b|"
    r"\b(?:fees?|fines?|charges?|penalt(?:y|ies))\b[^.!?;]{0,65}\bper\s+(?:day|booking|item|transaction|hour)\b|"
    r"\b(?:invoice|order|transaction|ticket)\s+(?:amounts?|totals?|prices?)\b", re.I,
)
DOMAIN_SCHEDULE = re.compile(
    r"\b(?:book|books?|borrowing|loan|loans?|checkout|return|rental|booking|invoice|"
    r"subscription|payment|parcel|appointment)\s+(?:return\s+)?(?:due|return|expiry|expiration)\s+dates?\b|"
    r"\b(?:borrowing|loan|book|checkout) (?:history|availability|limits?|records?)\b[^.!?;]{0,65}\bdue dates?\b|"
    r"\b(?:books?|loans?|returns?|invoices?|payments?|subscriptions?)\b[^.!?;]{0,40}"
    r"\b(?:are|is|be)\s+due\b", re.I,
)


PROJECT_PURPOSE = re.compile(r"^(?:build|develop|create|design)\s+(?:a|an|the)\b", re.I)


def application_data_passage(text: str) -> bool:
    """Require a data operation and affected data, or an explicit schema declaration."""
    text = text.strip().lstrip("-*• ")
    text = CONDITIONAL_PREFIX.sub("", text, count=1)
    if not (PROJECT_CONTEXT.search(text) or PROJECT_PURPOSE.match(text)) and (
        DOMAIN_CHARGE.search(text) or DOMAIN_SCHEDULE.search(text)
    ):
        return True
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
