"""Keep payment capability separate from the choice of payment service."""

import re
from collections.abc import Sequence

from ..schemas.analysis import Source
from ..schemas.extraction import CandidateQuote
from .evidence_validator import CLAUSE_BREAK

SERVICE = r"(?:(?:the|a|an|which)\s+)?(?:(?:specific|preferred|chosen)\s+)?(?:payment (?:provider|gateway|processor|service)|checkout (?:provider|gateway))"
PROVIDER_ONLY = re.compile(
    rf"(?:{SERVICE}\s+(?:(?:is|was|remains)\s+)?"
    r"(?:unspecified|not specified|not named|unclear|unknown|undecided|tbd|to be decided|yet to be selected|has not been selected)"
    rf"|(?:the (?:request|client) )?(?:does not specify|doesn't specify|does not name)\s+{SERVICE}"
    rf"|no\s+{SERVICE}\s+(?:was|is|has been)\s+(?:specified|named|chosen)"
    rf"|(?:it is unclear\s+)?which\s+{SERVICE}\s+(?:to use|will be used|should be used)(?:\s+is not specified)?)",
    re.IGNORECASE,
)
CHANNEL = r"(?:(?P<channel>online|card|credit card|debit card)\s+)?payments?"
ACTION = r"(?:accept|support|allow|enable|take|process|offer)"
PAYMENT_CONDITION = re.compile(r"\b(?:if|unless|provided that|subject to)\b", re.I)
ACTIVE = re.compile(
    rf"(?:(?:we|the (?:site|app|store|checkout))\s+(?:must|will|should)\s+)?"
    rf"(?:(?P<negative>do not|don't|not|never)\s+)?{ACTION}\s+(?:any\s+)?{CHANNEL}", re.I,
)
PASSIVE = re.compile(
    rf"{CHANNEL}\s+(?:must|will|should)\s+(?:(?P<negative>not|never)\s+)?be\s+"
    r"(?:accepted|supported|allowed|enabled|processed|offered)", re.I,
)
REQUIRED = re.compile(rf"{CHANNEL}\s+(?:is|are)\s+(?:(?P<negative>not)\s+)?required", re.I)
CUSTOMER = re.compile(
    r"(?:customers?|shoppers?|users?)\s+(?:must|can|should)\s+(?:(?P<negative>not|never)\s+)?"
    r"(?:be able to\s+)?pay\s+(?P<channel>online|by (?:card|credit card|debit card))", re.I,
)
PROHIBITION = re.compile(rf"(?P<negative>no)\s+{CHANNEL}(?:\s+(?:(?:is|are)\s+)?allowed)?", re.I)


def provider_only_ambiguity(hint: str | None) -> bool:
    """Recognize only hints whose entire statement concerns the service choice."""
    text = " ".join((hint or "").split()).rstrip(".?")
    text = re.sub(r"^online payments are (?:explicitly )?(?:requested|required), but ", "", text, flags=re.I)
    return bool(PROVIDER_ONLY.fullmatch(text))


def _position(clause: str) -> tuple[str, bool] | None:
    text = " ".join(clause.split()).rstrip(".!")
    for pattern in (ACTIVE, PASSIVE, REQUIRED, CUSTOMER, PROHIBITION):
        if match := pattern.fullmatch(text):
            channel = (match["channel"] or "").casefold().removeprefix("by ")
            return channel, bool(match["negative"])
    return None


def conflicting_payment_evidence(sources: Sequence[Source]) -> list[CandidateQuote]:
    """Find unqualified opposing positions. Keep narrower methods independent."""
    positive: dict[str, list[CandidateQuote]] = {}
    negative: dict[str, list[CandidateQuote]] = {}
    for source in sources:
        for passage in CLAUSE_BREAK.split(source.text):
            quote = passage.strip()
            if position := _position(quote):
                channel, denied = position
                positions = negative if denied else positive
                positions.setdefault(channel, []).append(CandidateQuote(source_id=source.source_id, quote=quote))
    conflicts = []
    for channel, statements in positive.items():
        opposition = negative.get(channel, [])
        if channel:
            opposition = [*opposition, *negative.get("", [])]
        if opposition:
            conflicts.extend(statements)
            conflicts.extend(opposition)
    return conflicts
