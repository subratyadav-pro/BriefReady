"""Ground routing and model ambiguity in the original client wording."""

from collections.abc import Mapping, Sequence
import re

from ..config.categories import Category
from ..config.feature_rules import functional_decision, standalone_implementation_choice
from ..schemas.analysis import Evidence, Source
from ..schemas.extraction import AmbiguityScope, CandidateQuote, RequirementCandidate
from .evidence_validator import decision_passages
from .source_assertions import independently_stated_capability

# Examine what the warning is about, regardless of the reported scope.
IMPLEMENTATION_DETAIL = re.compile(
    r"\b(?:provider|processor|gateway|service|vendor|method|mechanism|platform|"
    r"database|engine|format|encoding|file type|representation|credentials?)\b", re.I,
)
CAPABILITY_WARNING = re.compile(
    r"\b(?:whether|if|unless|optional|tentative|contradict\w*|conflict\w*|"
    r"who|when|how often|how many|which users|not required|not needed|not necessary|"
    r"may not|might not|may be excluded|prevent\w*)\b", re.I,
)
DETAIL_SUBJECTS = {
    "payment_functionality": re.compile(r"\b(?:payment|payments|checkout|processor|gateway|acquiring)\b", re.I),
    "deliverables": re.compile(r"\b(?:mobile|platform|operating system|devices?)\b", re.I),
    "core_functionality": re.compile(
        r"\b(?:authentication|login|log[ -]in|sign[ -]in|identity|credentials?|"
        r"notification|notifications|delivery|database|storage|persistence|export|reports?|file)\b", re.I,
    ),
}
ACTION_DETAIL = re.compile(
    r"\b(?:refunds?|partial payments?|minimum|maximum|limits?|approval|approve|guests?|"
    r"frequency|schedule|recipients?|audience|timing|expiry|expiration)\b", re.I,
)


def independently_routed_action(statement: str, passages: Sequence[str]) -> str | None:
    """Prefer a supported main action over keyword overlap or model category."""
    key = functional_decision(statement.strip())
    if key and any(functional_decision(text) == key for text in passages):
        return key
    return None


def atomic_candidates(
    candidate: RequirementCandidate, evidence: Sequence[Evidence], sources: Mapping[str, Source],
) -> list[RequirementCandidate]:
    """Separate an exact combined quote when it contains two distinct actions."""
    if candidate.ambiguity or candidate.ambiguity_scope or candidate.potential_conflict:
        return [candidate]
    for span in evidence:
        if candidate.statement.strip() != span.quote.strip():
            continue
        source = sources[span.source_id]
        parts = [source.text[left:right].strip() for left, right in decision_passages(source.text)
                 if span.start <= left < right <= span.end]
        if len(parts) == 2 and {functional_decision(part) for part in parts} == {
            "core_functionality", "payment_functionality",
        }:
            return [
                candidate.model_copy(update={
                    "category": Category.FUNCTIONAL_FEATURES, "statement": part,
                    "evidence": [CandidateQuote(source_id=span.source_id, quote=part)],
                })
                for part in parts
            ]
    return [candidate]


def implementation_only_warning(
    candidate: RequirementCandidate, key: str | None, passages: Sequence[str], source_passages: Sequence[str],
) -> bool:
    """An independent source commitment and an implementation-oriented warning are both required."""
    warning = candidate.ambiguity or ""
    subject = DETAIL_SUBJECTS.get(key)
    if subject is None or CAPABILITY_WARNING.search(warning) or ACTION_DETAIL.search(warning):
        return False
    if not any(independently_stated_capability(key, passage) for passage in passages):
        return False
    # A mislabelled or omitted scope needs positive evidence about the warning's subject.
    if candidate.ambiguity_scope != AmbiguityScope.IMPLEMENTATION:
        return bool(IMPLEMENTATION_DETAIL.search(warning) and subject.search(warning))
    # A stated implementation scope can describe the method elliptically.
    return bool(IMPLEMENTATION_DETAIL.search(warning) or subject.search(warning) or any(
        standalone_implementation_choice(passage) and subject.search(passage) for passage in source_passages
    ))
