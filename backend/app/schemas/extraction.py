from enum import StrEnum

from .analysis import ContractModel, Text
from ..config.categories import Category


class CandidateBasis(StrEnum):
    EXPLICIT = "explicit"
    INFERRED = "inferred"


class CandidateQuote(ContractModel):
    source_id: Text
    quote: Text


class RequirementCandidate(ContractModel):
    category: Category
    statement: Text
    basis: CandidateBasis
    evidence: list[CandidateQuote]
    ambiguity: Text | None
    potential_conflict: Text | None


class ExtractionResult(ContractModel):
    candidates: list[RequirementCandidate]
