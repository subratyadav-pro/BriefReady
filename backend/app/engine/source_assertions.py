"""Recognize a small set of explicit source clauses without reusing model wording."""

import re
from collections.abc import Sequence

from ..config.decision_rules import CONTENT_MATERIAL
from ..config.categories import Category
from ..config.feature_rules import FEATURE_CONDITION, MOBILE_DELIVERABLE, PAYMENT_ASSERTION, feature_directive
from .ambiguity_detector import CALENDAR_DATE, NEGATION, TENTATIVE, deadline_values, numeric_dimension
from .evidence_validator import CLAUSE_BREAK

CONTENT_ACTOR = r"(?:(?:the |our )?(?:client|customer|owner|developer|team|marketing team)|I|we)\b"
PAGE_LIST = re.compile(
    r"\b(?:page list|site map|sitemap|required pages|pages (?:are|include|must include|remain|tbd)|"
    r"include [^.!?;]{1,100}\bpages?|(?:home|contact|about) page)\b", re.I,
)
NAVIGATION_LIST = re.compile(
    r"^(?:a |the )?(?:main |primary )?navigation (?:bar|menu) "
    r"(?:containing|must contain|must include|includes|must link to|links to)\s+(?P<destinations>[^.!?;]+)[.!]?\s*$", re.I,
)
NON_DESTINATIONS = re.compile(r"\b(?:labels? only|headings?|anchors?|same page|scroll|external|examples?|placeholders?|tabs? only)\b", re.I)
DECISION_SUMMARY = re.compile(
    r"^(?:there (?:are|remain) no (?:pending|open|outstanding) decisions"
    r"(?: (?:in|within) (?:the )?(?:agreed |approved )?(?:project )?scope)?|"
    r"all (?:requirements|decisions)\b[^.!?;]{0,180}\b(?:stated|listed|described) above "
    r"(?:are|have been) approved(?: by [\w -]{1,65})?)[.!]?$", re.I,
)


def required_pages_evidence(text: str) -> bool:
    """Recognize an explicit page decision or a committed list of site destinations."""
    return bool(not NON_DESTINATIONS.search(text) and (PAGE_LIST.search(text) or navigation_destinations(text)))


def navigation_destinations(text: str) -> bool:
    match = NAVIGATION_LIST.fullmatch(text.strip().lstrip("-*• "))
    if not match or NON_DESTINATIONS.search(match["destinations"]):
        return False
    labels = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", match["destinations"])
    return len(labels) >= 2 and all(label[:1].isupper() and re.fullmatch(r"[\w '&/-]{1,40}", label) for label in labels)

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


def corroborated_decision(statement: str, passages: Sequence[str]) -> tuple[Category, str] | None:
    """Route only a complete cited assertion, preserving its exact wording and flags."""
    text = statement.strip().lstrip("-*• ")
    if not any(text == passage.strip().lstrip("-*• ") for passage in passages):
        return None
    if required_pages_evidence(text) and (navigation_destinations(text) or re.match(
        r"^(?:(?:do not )?include|(?:the )?(?:required pages|page list|site map)|(?:the )?(?:website|site) must include)\b", text, re.I,
    )):
        return Category.DELIVERABLES, "required_pages"
    if re.match(r"^(?:the )?(?:first release (?:covers|includes|is limited to)|project includes|scope (?:includes|is limited to))\b", text, re.I):
        return Category.OBJECTIVE_SCOPE, "scope"
    if numeric_dimension(Category.TIMELINE, text) == "primary" and (
        explicit_source_assertion("delivery_deadline", text) or (deadline_values(text) and re.match(
            r"^(?:the )?final (?:delivery|acceptance and deployment) deadline\s*:", text, re.I,
        ))
    ):
        return Category.TIMELINE, "delivery_deadline"
    if explicit_source_assertion("content_owner", text):
        return Category.RESPONSIBILITIES_CONTENT, "content_owner"
    if re.match(r"^(?:the )?(?:(?:acceptance test passes when|project will be accepted when)\b|acceptance criteria\s*:)", text, re.I) and re.search(r"\d", text):
        return Category.ACCEPTANCE_CRITERIA, "acceptance_criteria"
    if re.fullmatch(r"(?i:(?:the )?(?:payment|checkout) (?:gateway|provider|processor))\s*:\s*[A-Z][\w-]*(?: [A-Z][\w-]*){0,2}[.!]?", text):
        return Category.CONSTRAINTS_INTEGRATIONS, "payment_provider"
    return None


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
