"""Recognize bounded requirement annotations in verbatim client wording."""

import re
from collections.abc import Mapping

from ..schemas.analysis import PriorityAssignment, PrioritySource, Requirement, RequirementFacet, ScopePriority, Source
from .evidence_validator import enclosing_clause

PRIORITY_LABEL = re.compile(r"^\s*(must[ -]have|should[ -]have|could[ -]have|out of scope|"
                            r"not included in the current scope)\s*:\s*(\S.*)", re.I)
PRIORITIES = {
    "must have": ScopePriority.MUST_HAVE,
    "should have": ScopePriority.SHOULD_HAVE,
    "could have": ScopePriority.COULD_HAVE,
    "out of scope": ScopePriority.OUT_OF_SCOPE,
    "not included in the current scope": ScopePriority.OUT_OF_SCOPE,
}

QUALITY = re.compile(
    r"\b(?:must|shall|will)\s+(?:(?:load|respond|finish|complete|process\s+[^.;]{1,60}?)\s+"
    r"(?:within|in less than|in at most|under)\s+\d+(?:\.\d+)?\s*(?:ms|milliseconds?|seconds?|minutes?)\b|"
    r"(?:be available|maintain (?:an? )?uptime of|achieve (?:an? )?uptime of)\s+(?:at least\s+)?\d+(?:\.\d+)?\s*%|"
    r"(?:comply with|meet)\s+WCAG\s+\d(?:\.\d+)?\s+A{1,3}\b)", re.I,
)
DEPENDENCY = re.compile(r"\b(?:depends? on|is blocked until|cannot start until|requires prior)\s+\S", re.I)


def requirement_facet(text: str) -> RequirementFacet | None:
    if QUALITY.search(text):
        return RequirementFacet.QUALITY
    if DEPENDENCY.search(text):
        return RequirementFacet.DEPENDENCY
    return None


def explicit_priority(item: Requirement, sources: Mapping[str, Source]) -> PriorityAssignment | None:
    """Only use an explicit label attached to this decision's own wording."""
    values = set()
    statement = item.requirement.casefold().strip()
    for span in item.evidence:
        if statement not in span.quote.casefold():
            continue
        clause = enclosing_clause(sources[span.source_id], span).strip()
        label = PRIORITY_LABEL.fullmatch(clause)
        if label and statement in (clause.casefold(), label[2].strip().casefold()):
            values.add(PRIORITIES[label[1].casefold().replace("-", " ")])
    if len(values) == 1:
        return PriorityAssignment(value=next(iter(values)), source=PrioritySource.REQUEST)
    return None
