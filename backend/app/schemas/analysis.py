from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..config.categories import Category

MAX_REQUEST_CHARACTERS = 10_000
MAX_ANSWER_CHARACTERS = 2_000
MAX_ANSWERS = 20
MAX_BODY_BYTES = 128 * 1024

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
AnswerText = Annotated[Text, Field(max_length=MAX_ANSWER_CHARACTERS)]
RequestText = Annotated[Text, Field(max_length=MAX_REQUEST_CHARACTERS)]
Count = Annotated[int, Field(ge=0, strict=True)]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceKind(StrEnum):
    ORIGINAL = "original"
    CLARIFICATION = "clarification"


class RequirementStatus(StrEnum):
    CONFIRMED = "confirmed"
    UNCLEAR = "unclear"
    MISSING = "missing"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    EDITED = "edited"


class Origin(StrEnum):
    EXTRACTED = "extracted"
    GAP = "gap"
    USER = "user"


class Priority(StrEnum):
    CRITICAL = "critical"
    NORMAL = "normal"


class ConflictResolution(StrEnum):
    SOURCE = "source"
    CUSTOM = "custom"


class ScopePriority(StrEnum):
    MUST_HAVE = "must_have"
    SHOULD_HAVE = "should_have"
    COULD_HAVE = "could_have"
    OUT_OF_SCOPE = "out_of_scope"


class PrioritySource(StrEnum):
    REQUEST = "request"
    USER = "user"


class RequirementFacet(StrEnum):
    QUALITY = "quality"
    DEPENDENCY = "dependency"


class PriorityAssignment(ContractModel):
    value: ScopePriority
    source: PrioritySource


class Source(ContractModel):
    model_config = ConfigDict(frozen=True)

    source_id: Text
    kind: SourceKind
    text: RequestText

    @model_validator(mode="after")
    def limit_clarification_text(self) -> Self:
        if self.kind == SourceKind.CLARIFICATION and len(self.text) > MAX_ANSWER_CHARACTERS:
            raise ValueError("Clarification source exceeds the answer limit.")
        return self


class Evidence(ContractModel):
    source_id: Text
    quote: Text
    start: Count
    end: Count

    @model_validator(mode="after")
    def check_span(self) -> Self:
        if self.end - self.start != len(self.quote):
            raise ValueError("The span length must match the quote in Unicode code points.")
        return self


class Requirement(ContractModel):
    id: Text
    category: Category
    requirement: Text
    status: RequirementStatus
    evidence: list[Evidence]
    reason: Text
    critical: Annotated[bool, Field(strict=True)]
    review_status: ReviewStatus
    origin: Origin
    # Omit absent annotations so previously signed snapshots retain their exact payload.
    facet: RequirementFacet | None = Field(default=None, exclude_if=lambda value: value is None)
    scope_priority: PriorityAssignment | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        if self.status == RequirementStatus.CONFIRMED and not self.evidence:
            raise ValueError("Confirmed requirements need evidence.")
        if self.status == RequirementStatus.MISSING and self.evidence:
            raise ValueError("Missing decisions must have an empty evidence list.")
        return self


class ClarificationAnswer(ContractModel):
    requirement_id: Text
    question_id: Text | None = None
    answer: AnswerText
    resolution: ConflictResolution | None = Field(default=None, exclude_if=lambda value: value is None)


class Clarification(ClarificationAnswer):
    id: Text
    source_id: Text


class Question(ContractModel):
    id: Text
    requirement_id: Text
    text: Text
    priority: Priority
    conflict_evidence: tuple[Evidence, Evidence] | None = Field(default=None, exclude_if=lambda value: value is None)
    follow_up: bool = Field(default=False, exclude_if=lambda value: not value, strict=True)


class CategoryReadiness(ContractModel):
    category: Category
    applicable: Annotated[bool, Field(strict=True)]
    resolved: Annotated[bool, Field(strict=True)]
    reason: Text

    @model_validator(mode="after")
    def check_resolution(self) -> Self:
        if self.resolved and not self.applicable:
            raise ValueError("Only applicable categories can be resolved.")
        return self


def readiness_percentage(resolved: int, total: int) -> int | None:
    # Round half up to the nearest integer percentage using integer arithmetic.
    return (200 * resolved + total) // (2 * total) if total else None


class Readiness(ContractModel):
    resolved_categories: Count
    total_applicable_categories: Count
    score: Annotated[int, Field(ge=0, le=100, strict=True)] | None
    categories: list[CategoryReadiness]
    blocker_ids: list[Text]

    @model_validator(mode="after")
    def check_summary(self) -> Self:
        if len({item.category for item in self.categories}) != len(self.categories):
            raise ValueError("Readiness categories must be unique.")
        resolved = sum(item.resolved for item in self.categories)
        total = sum(item.applicable for item in self.categories)
        score = readiness_percentage(resolved, total)
        if (resolved, total, score) != (
            self.resolved_categories, self.total_applicable_categories, self.score
        ):
            raise ValueError("Readiness counts and score must match the category results.")
        if len(set(self.blocker_ids)) != len(self.blocker_ids):
            raise ValueError("Blocker IDs must be unique.")
        return self


class ChecklistItem(ContractModel):
    requirement_id: Text
    text: Text


class Analysis(ContractModel):
    analysis_id: Text
    revision: Annotated[int, Field(ge=1, strict=True)]
    sources: list[Source]
    requirements: list[Requirement]
    questions: list[Question]
    readiness: Readiness
    brief: str
    checklist: list[ChecklistItem]
    warnings: list[str]
    snapshot_token: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    clarifications: Annotated[list[Clarification], Field(max_length=MAX_ANSWERS)] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_source_history(self) -> Self:
        sources = {source.source_id: source for source in self.sources}
        if len(sources) != len(self.sources):
            raise ValueError("Source IDs must be unique.")
        if sum(source.kind == SourceKind.ORIGINAL for source in self.sources) != 1:
            raise ValueError("An analysis needs exactly one original source.")
        clarification_sources = {
            source.source_id for source in self.sources if source.kind == SourceKind.CLARIFICATION
        }
        if clarification_sources != {answer.source_id for answer in self.clarifications}:
            raise ValueError("Clarification sources must match the recorded answer history.")
        if len(clarification_sources) != len(self.clarifications) or len({
            answer.id for answer in self.clarifications
        }) != len(self.clarifications):
            raise ValueError("Clarification IDs and their source references must be unique.")
        for answer in self.clarifications:
            if sources[answer.source_id].text != answer.answer:
                raise ValueError("An answer must match its clarification source.")
        for requirement in self.requirements:
            for span in requirement.evidence:
                source = sources.get(span.source_id)
                if source is None or source.text[span.start:span.end] != span.quote:
                    raise ValueError("Evidence must match its declared source and offsets.")
        return self

    @model_validator(mode="after")
    def check_current_references(self) -> Self:
        requirements = {requirement.id: requirement for requirement in self.requirements}
        if len(requirements) != len(self.requirements):
            raise ValueError("Requirement IDs must be unique.")
        if len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique.")
        links = [item.requirement_id for item in (*self.questions, *self.checklist)]
        if any(link not in requirements for link in links):
            raise ValueError("Questions and checklist items must reference current requirements.")
        for question in self.questions:
            if question.conflict_evidence:
                item = requirements[question.requirement_id]
                first, second = question.conflict_evidence
                if item.status != RequirementStatus.UNCLEAR or first.quote == second.quote or any(
                    span not in item.evidence for span in question.conflict_evidence
                ):
                    raise ValueError("A conflict question must cite two different spans from its open decision.")
        blockers = {
            item.id for item in self.requirements
            if item.critical and item.status != RequirementStatus.CONFIRMED
        }
        if set(self.readiness.blocker_ids) != blockers:
            raise ValueError("Blocker IDs must match critical unresolved requirements.")
        return self
