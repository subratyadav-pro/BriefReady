"""Group alternate citations of the same source action without merging distinct features."""

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from hashlib import sha256
import re

from ..schemas.analysis import Requirement, Source
from .conflict_reconciliation import instruction
from .evidence_validator import scoped_decision_passages

CORE_ID = "decision:core_functionality"
CORE_CHILD_PREFIX = f"{CORE_ID}:"


def _proposition(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def core_child_id(text: str) -> str:
    return CORE_CHILD_PREFIX + sha256(_proposition(text).encode()).hexdigest()[:24]


def is_core_id(identifier: str) -> bool:
    return identifier == CORE_ID or identifier.startswith(CORE_CHILD_PREFIX)


def _source_propositions(source: Source):
    for start, end, conditions in scoped_decision_passages(source.text):
        quote = source.text[start:end].strip()
        if not quote:
            continue
        action = instruction(quote, conditions)
        wording = _proposition(quote)
        identity = _proposition(" ".join(part for part in action.scope if part != "command")) if action else wording
        yield start, end, identity, wording


def group_core_decisions(
    requirements: Sequence[Requirement], sources: Mapping[str, Source],
) -> Iterator[tuple[str, list[Requirement]]]:
    positions = {identifier: index for index, identifier in enumerate(sources)}
    passages = {identifier: list(_source_propositions(source)) for identifier, source in sources.items()}
    grouped: dict[str, list[Requirement]] = defaultdict(list)
    order: dict[str, tuple[int, int]] = {}
    for item in requirements:
        anchors = [
            (positions[span.source_id], start, identity, wording)
            for span in item.evidence
            for start, end, identity, wording in passages[span.source_id]
            if start <= span.start < span.end <= end
            and identity
        ]
        proposition = _proposition(item.requirement)
        primary = [anchor for anchor in anchors if f" {proposition} " in f" {anchor[3]} "]
        rank, start, key, _ = min(primary or anchors or [(len(positions), 0, proposition, proposition)])
        order[key] = min(order.get(key, (rank, start)), (rank, start))
        grouped[key].append(item)
    for index, key in enumerate(sorted(grouped, key=lambda key: (order[key], key))):
        identifier = CORE_ID if index == 0 else core_child_id(key)
        yield identifier, grouped[key]
