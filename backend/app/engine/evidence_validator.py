"""Exact quotation matching against the immutable client sources."""

from collections.abc import Mapping, Sequence
import re

from ..config.feature_rules import COMMITMENT_PREFIX, FEATURE_CONDITION, OPEN_IMPLEMENTATION_CLAUSE, functional_decision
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
CONJUNCTION = re.compile(r"(?:,\s*|\s+)(?:and|but)\s+", re.I)


def decision_passages(text: str):
    """Split distinct main actions while keeping a condition with its own action."""
    start = 0
    for boundary in (*CLAUSE_BREAK.finditer(text), None):
        end = boundary.start() if boundary else len(text)
        passage = text[start:end]
        if not FEATURE_CONDITION.match(passage.lstrip()):
            for joint in CONJUNCTION.finditer(passage):
                left = passage[:joint.start()].strip()
                right = passage[joint.end():].strip()
                left_key, right_key = functional_decision(left), functional_decision(right)
                if left_key and right_key and left_key != right_key and COMMITMENT_PREFIX.match(right):
                    yield start, start + joint.start()
                    start += joint.end()
                    break
        yield start, end
        start = boundary.end() if boundary else end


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
    for left, right in decision_passages(source.text):
        if left <= span.start < right:
            start = left
        if left < span.end <= right:
            end = right
            break
    return source.text[start:end]
