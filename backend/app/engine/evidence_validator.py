"""Exact quotation matching against the immutable client sources."""

from collections.abc import Mapping, Sequence
import re

from ..config.feature_rules import OPEN_IMPLEMENTATION_CLAUSE
from ..schemas.analysis import Evidence, Source
from ..schemas.extraction import CandidateQuote


class EvidenceValidationError(ValueError):
    """A quotation cannot be tied to its declared source."""


# A separately stated, open implementation choice does not qualify the capability.
# Leave conditional or exclusion phrases in the same clause for the classifier.
CLAUSE_BREAK = re.compile(
    rf"[;\r\n]+|(?<=[.!?])\s+|(?:,\s+(?:(?:but|and)\s+)?|\s+(?:but|and)\s+|\s+[\u2013\u2014]\s+)"
    rf"(?={OPEN_IMPLEMENTATION_CLAUSE}[ \t]*(?:[.!?;\r\n]|$))",
    re.IGNORECASE,
)


def index_sources(sources: Sequence[Source]) -> dict[str, Source]:
    indexed = {source.source_id: source for source in sources}
    if len(indexed) != len(sources):
        raise EvidenceValidationError("Source IDs must be unique.")
    return indexed


def validate_evidence(
    quotations: Sequence[CandidateQuote], sources: Mapping[str, Source]
) -> list[Evidence]:
    """Return every exact occurrence, in quote order then source offset order."""
    matches: dict[tuple[str, int, int], Evidence] = {}
    for item in quotations:
        source = sources.get(item.source_id)
        if source is None:
            raise EvidenceValidationError("Evidence refers to an unknown source.")
        start = source.text.find(item.quote)
        if start < 0:
            raise EvidenceValidationError("The quotation does not appear verbatim in its source.")
        while start >= 0:
            end = start + len(item.quote)
            key = (item.source_id, start, end)
            if key not in matches:
                matches[key] = Evidence(
                    source_id=item.source_id, quote=item.quote, start=start, end=end
                )
            start = source.text.find(item.quote, start + 1)
    return list(matches.values())


def enclosing_clause(source: Source, span: Evidence) -> str:
    """Keep nearby qualifiers, including any negation outside the quoted span."""
    start, end = 0, len(source.text)
    for boundary in CLAUSE_BREAK.finditer(source.text):
        if boundary.end() <= span.start:
            start = boundary.end()
        elif boundary.start() >= span.end:
            end = boundary.start()
            break
    return source.text[start:end]
