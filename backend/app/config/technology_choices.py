"""Bounded, role-labelled technology selections in original project text."""

import re


LABELLED_CHOICE = re.compile(
    r"^(?P<role>programming language|(?:frontend|backend) framework|(?:mobile|desktop|target) platform|"
    r"API integration|notification (?:delivery )?(?:service|provider))"
    r"\s*:\s*(?P<value>[^.!?;]{1,125})[.!]?$", re.I,
)
DATABASE_OPTIONS = re.compile(r"^database (?:options|alternatives)\s*:\s*(?P<value>[^.!?;]{1,125})[.!]?$", re.I)
MOBILE_FRAMEWORK = re.compile(r"^use (?P<value>Flutter|React Native|Ionic) for the mobile app[.!]?$", re.I)
NAMED_VALUE = re.compile(r"[A-Za-z][A-Za-z0-9+#._-]*(?: [A-Za-z][A-Za-z0-9+#._-]*){0,3}")
OPEN_VALUE = re.compile(
    r"\b(?:or|versus|either|if|unless|provided that|subject to|pending|TBD|undecided|"
    r"consider|maybe|example|compare|optional|unspecified|not|without|no preference)\b", re.I,
)
GENERIC_VALUE = re.compile(r"^(?:a|an|any|some|the|suitable|preferred|existing|new)\b", re.I)
ROLE_ALIASES = {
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
    if not (match := LABELLED_CHOICE.fullmatch(text)):
        return None
    role, value = match["role"].casefold(), match["value"].strip()
    if OPEN_VALUE.search(value):
        return ROLE_ALIASES.get(role, role), value, True
    if NAMED_VALUE.fullmatch(value) and not GENERIC_VALUE.match(value):
        return ROLE_ALIASES.get(role, role), value, False
    return None
