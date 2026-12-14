"""Exact quotation matching against the immutable client sources."""

from collections.abc import Mapping, Sequence
import re

from ..config.feature_rules import (
    COMMITMENT_PREFIX, CONDITIONAL_PREFIX, OPEN_IMPLEMENTATION_CLAUSE, bare_capability, functional_decision,
)
from ..schemas.analysis import Evidence, Source
from ..schemas.extraction import CandidateQuote


class EvidenceValidationError(ValueError):
    """A quotation cannot be tied to its declared source."""


# A separately stated, open implementation choice does not qualify the capability.
# Leave conditional or exclusion phrases in the same clause for the classifier.
CLAUSE_BREAK = re.compile(
    rf"[;\r\n]+|(?<=[.!?])\s+|,\s+but\s+(?=I\s+(?:also\s+)?want\s+)|(?:,\s+(?:(?:but|and)\s+)?|\s+(?:but|and)\s+|\s+[\u2013\u2014]\s+)"
    rf"(?={OPEN_IMPLEMENTATION_CLAUSE}[ \t]*(?:[.!?;\r\n]|$))",
    re.IGNORECASE,
)
CONJUNCTION = re.compile(r"(?:,\s*|\s+)(?:and|but)\s+", re.I)
SUBORDINATE_SUBJECT = re.compile(
    r"\b(?:is|are|was|were|before|after|when|while|until|unless|if|except|provided that|subject to)\b", re.I,
)
SHARED_TRAILER = re.compile(r"\b(?:both|in both cases)\s+(?:if|unless|provided that|subject to)\b[^;.!?]*[.!?]?$", re.I)


def _decision_regions(text: str):
    start = 0
    for boundary in (*CLAUSE_BREAK.finditer(text), None):
        end = boundary.start() if boundary else len(text)
        passage = text[start:end]
        conditional = CONDITIONAL_PREFIX.match(passage.lstrip())
        shared_start = start if conditional else None
        shared_end = end if SHARED_TRAILER.search(passage) else None
        offset = 0
        for joint in CONJUNCTION.finditer(passage):
            left = passage[offset:joint.start()].strip()
            right = passage[joint.end():].strip()
            commitment = COMMITMENT_PREFIX.match(right)
            left_action = CONDITIONAL_PREFIX.sub("", left, count=1)
            independent_actor = commitment and not SUBORDINATE_SUBJECT.search(commitment[0])
            independent_commands = (bare_capability(left_action) and bare_capability(right)
                                    and not SUBORDINATE_SUBJECT.search(left_action))
            if (independent_actor or independent_commands) and functional_decision(left) and functional_decision(right):
                yield start + offset, start + joint.start(), shared_start, shared_end
                offset = joint.end()
        yield start + offset, end, shared_start, shared_end
        start = boundary.end() if boundary else end


def decision_passages(text: str):
    """Yield exact source ranges for independently stated actions."""
    for left, right, _, _ in _decision_regions(text):
        yield left, right


def scoped_decision_passages(text: str):
    """Yield verbatim action ranges and their shared source qualifications."""
    for left, right, shared_start, shared_end in _decision_regions(text):
        leading = CONDITIONAL_PREFIX.match(text[shared_start:right].lstrip()) if shared_start is not None else None
        trailing = SHARED_TRAILER.search(text[left:shared_end]) if shared_end is not None else None
        yield left, right, tuple(condition[0].strip() for condition in (leading, trailing) if condition)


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
        if item._span is not None:
            start, end = item._span
            if not 0 <= start < end <= len(source.text) or source.text[start:end] != item.quote:
                raise EvidenceValidationError("Indexed evidence does not match its source range.")
            key = (item.source_id, start, end)
            matches[key] = Evidence(source_id=item.source_id, quote=item.quote, start=start, end=end)
            continue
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
    for left, right, shared_start, shared_end in _decision_regions(source.text):
        if left <= span.start < right:
            start = shared_start if shared_start is not None else left
        if left < span.end <= right:
            end = shared_end if shared_end is not None else right
            break
    return source.text[start:end]


def quoted_action_clause(source: Source, span: Evidence) -> str:
    """Use the action's own words for matching and checking its polarity."""
    for left, right in decision_passages(source.text):
        if left <= span.start < span.end <= right:
            return source.text[left:right]
    return enclosing_clause(source, span)


def shared_condition_quotes(source: Source, span: Evidence) -> list[CandidateQuote]:
    """Return each shared condition's exact wording when the action omits it."""
    for left, right, conditions in scoped_decision_passages(source.text):
        if left <= span.start < right:
            return [CandidateQuote(source_id=source.source_id, quote=condition)
                    for condition in conditions if condition not in span.quote]
    return []
