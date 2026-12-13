from typing import Annotated, Self

from pydantic import Field, model_validator

from .analysis import (
    MAX_ANSWERS, Analysis, ClarificationAnswer, ConflictResolution, ContractModel,
    RequestText, ReviewStatus, ScopePriority, Text,
)


class AnalyzeRequest(ContractModel):
    request_text: RequestText


class RequirementEdit(ContractModel):
    requirement_id: Text
    proposed_text: Text | None = None
    review_status: ReviewStatus | None = None
    scope_priority: ScopePriority | None = None

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if self.proposed_text is None and self.review_status is None and "scope_priority" not in self.model_fields_set:
            raise ValueError("An edit needs proposed text, a review status, or a scope priority change.")
        return self


class RefineRequest(ContractModel):
    previous: Analysis
    answers: Annotated[list[ClarificationAnswer], Field(max_length=MAX_ANSWERS)] = Field(default_factory=list)
    edits: list[RequirementEdit] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_changes(self) -> Self:
        if not (self.answers or self.edits):
            raise ValueError("Refinement needs at least one answer or edit.")
        if len(self.previous.clarifications) + len(self.answers) > MAX_ANSWERS:
            raise ValueError("The session answer limit has been reached.")

        if len({edit.requirement_id for edit in self.edits}) != len(self.edits):
            raise ValueError("Submit at most one edit per requirement.")

        requirement_ids = {item.id for item in self.previous.requirements}
        question_targets = {question.id: question.requirement_id for question in self.previous.questions}
        if any(item.requirement_id not in requirement_ids for item in (*self.answers, *self.edits)):
            raise ValueError("Answers and edits must reference current requirements.")
        if any(answer.question_id is not None and question_targets.get(answer.question_id) != answer.requirement_id
               for answer in self.answers):
            raise ValueError("A linked question must belong to the answered requirement.")
        questions = {question.id: question for question in self.previous.questions}
        for answer in self.answers:
            if answer.resolution is None:
                continue
            question = questions.get(answer.question_id)
            if question is None or not question.conflict_evidence:
                raise ValueError("A resolution must reference a current conflict question.")
            if answer.resolution == ConflictResolution.SOURCE and not any(
                span.quote == answer.answer for span in question.conflict_evidence
            ):
                raise ValueError("Choose one of the original instructions for this conflict.")
            if sum(entry.requirement_id == answer.requirement_id for entry in self.answers) > 1:
                raise ValueError("Send only one resolution for each conflict.")
        return self
