"""Bounded, role-labelled technology selections in original project text."""

import re


TECHNOLOGY_ROLE = (
    r"programming language|(?:frontend|backend)(?: framework)?|(?:css|styling) framework|"
    r"authentication(?: method)?|(?:mobile|desktop|target) platform|"
    r"API integration|notification (?:delivery )?(?:service|provider)"
)
LABELLED_CHOICE = re.compile(
    rf"^(?P<role>{TECHNOLOGY_ROLE})"
    r"\s*:\s*(?P<value>[^.!?;]{1,125})[.!]?$", re.I,
)
DIRECT_CHOICE = re.compile(
    rf"^use (?P<value>[^.!?;]{{1,125}}?) (?:for|as) (?:the )?(?P<role>{TECHNOLOGY_ROLE})[.!]?$", re.I,
)
REQUIRED_CHOICE = re.compile(
    rf"^(?:the )?(?P<role>{TECHNOLOGY_ROLE}|database) (?:must|shall|will) use (?P<value>[^!?;]{{1,125}})$", re.I,
)
PASSIVE_DATABASE = re.compile(r"^(?P<value>[A-Za-z][\w.-]*) (?:must|shall|will) be used as the database[.!]?$", re.I)
QUALIFIED_CHOICE = re.compile(r"(?P<value>.+?) with (?:Python [0-9]+(?:\.[0-9]+)*|role-based access control)$", re.I)
STACK_LABEL = re.compile(r"^(?:technology|technical|tech) stack\s*:\s*(?P<items>[^!?;]{1,125})$", re.I)
DATABASE_OPTIONS = re.compile(r"^database (?:options|alternatives)\s*:\s*(?P<value>[^.!?;]{1,125})[.!]?$", re.I)
MOBILE_FRAMEWORK = re.compile(r"^use (?P<value>Flutter|React Native|Ionic) for the mobile app[.!]?$", re.I)
NAMED_VALUE = re.compile(r"[A-Za-z][A-Za-z0-9+#._-]*(?: [A-Za-z][A-Za-z0-9+#._-]*){0,3}")
OPEN_VALUE = re.compile(
    r"\b(?:or|versus|either|if|unless|provided that|subject to|pending|TBD|undecided|"
    r"consider|maybe|example|compare|optional|unspecified|not|without|no preference)\b", re.I,
)
GENERIC_VALUE = re.compile(r"^(?:a|an|any|some|the|suitable|preferred|existing|new)\b", re.I)
ROLE_ALIASES = {
    "frontend": "frontend framework",
    "backend": "backend framework",
    "styling framework": "css framework",
    "authentication method": "authentication",
    "notification delivery service": "notification",
    "notification delivery provider": "notification",
    "notification service": "notification",
    "notification provider": "notification",
}


def technology_selection(text: str) -> tuple[str, str, bool] | None:
    """Return the stated role, value and whether the selection needs review."""
    text = text.strip().lstrip("-*• ")
    if match := MOBILE_FRAMEWORK.fullmatch(text):
        return "mobile framework", match["value"], False
    if match := DATABASE_OPTIONS.fullmatch(text):
        return "database", match["value"], True
    if match := PASSIVE_DATABASE.fullmatch(text):
        return "database", match["value"], False
    if not (match := LABELLED_CHOICE.fullmatch(text) or DIRECT_CHOICE.fullmatch(text) or REQUIRED_CHOICE.fullmatch(text)):
        return None
    role, value = match["role"].casefold(), match["value"].strip().removesuffix(".")
    if OPEN_VALUE.search(value):
        return ROLE_ALIASES.get(role, role), value, True
    if NAMED_VALUE.fullmatch(value) and not GENERIC_VALUE.match(value):
        return ROLE_ALIASES.get(role, role), value, False
    if role in {"frontend", "frontend framework"} and all(
        NAMED_VALUE.fullmatch(part) and not GENERIC_VALUE.match(part) for part in value.split(" and ")
    ):
        return "frontend framework", value, False
    if (qualified := QUALIFIED_CHOICE.fullmatch(value)) and NAMED_VALUE.fullmatch(qualified["value"]):
        return ROLE_ALIASES.get(role, role), qualified["value"], False
    return None


def named_technology_stack(text: str) -> bool:
    match = STACK_LABEL.fullmatch(text.strip().lstrip("-*• "))
    if not match:
        return False
    values = re.split(r",\s*(?:and\s+)?|\s+and\s+", match["items"].rstrip(". "), flags=re.I)
    return len(values) >= 2 and all(NAMED_VALUE.fullmatch(value.strip()) and not OPEN_VALUE.search(value)
                                   and not GENERIC_VALUE.match(value.strip()) for value in values)
