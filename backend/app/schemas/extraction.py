from enum import StrEnum

from pydantic import PrivateAttr, model_validator

from .analysis import ContractModel, Text
from ..config.categories import Category


class CandidateBasis(StrEnum):
    EXPLICIT = "explicit"
    INFERRED = "inferred"


class AmbiguityScope(StrEnum):
    DECISION = "decision"
    IMPLEMENTATION = "implementation"


class CandidateQuote(ContractModel):
    source_id: Text
    quote: Text
    _span: tuple[int, int] | None = PrivateAttr(default=None)


class RequirementCandidate(ContractModel):
    category: Category
    statement: Text
    basis: CandidateBasis
    evidence: list[CandidateQuote]
    ambiguity: Text | None
    potential_conflict: Text | None
    ambiguity_scope: AmbiguityScope | None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_candidate(cls, values):
        # Both providers request explicit nulls. Older fixtures and adapters may omit the field.
        if isinstance(values, dict) and "ambiguity_scope" not in values:
            return {**values, "ambiguity_scope": None}
        return values


class ExtractionResult(ContractModel):
    candidates: list[RequirementCandidate]
    _incomplete: bool = PrivateAttr(default=False)
    _coverage_limited: bool = PrivateAttr(default=False)
    _uncovered: tuple[tuple[str, int, int, str], ...] = PrivateAttr(default=())
