"""Record client answers without overwriting working source history."""

from collections.abc import Sequence
from dataclasses import dataclass

from ..schemas.analysis import MAX_ANSWERS, Clarification, ClarificationAnswer, Question, Requirement, Source
from .input_processor import prepare_clarification


@dataclass(frozen=True)
class ClarificationHistory:
    sources: tuple[Source, ...]
    answers: tuple[Clarification, ...] = ()

    def record(
        self, answers: Sequence[ClarificationAnswer], *,
        requirements: Sequence[Requirement], questions: Sequence[Question],
    ) -> "ClarificationHistory":
        if len(self.answers) + len(answers) > MAX_ANSWERS:
            raise ValueError("The session answer limit has been reached.")
        requirement_ids = {item.id for item in requirements}
        question_targets = {question.id: question.requirement_id for question in questions}

        added_sources = []
        added_answers = []
        latest = {entry.requirement_id: (entry.answer.strip(), entry.resolution) for entry in self.answers}
        for answer in answers:
            if answer.requirement_id not in requirement_ids:
                raise ValueError("An answer must reference a current requirement.")
            if answer.question_id is not None and question_targets.get(answer.question_id) != answer.requirement_id:
                raise ValueError("A linked question must belong to the answered requirement.")
            value = (answer.answer.strip(), answer.resolution)
            if latest.get(answer.requirement_id) == value:
                continue
            latest[answer.requirement_id] = value
            source = prepare_clarification(answer.answer)
            added_sources.append(source)
            added_answers.append(Clarification(
                id=f"answer:{source.source_id}", source_id=source.source_id,
                requirement_id=answer.requirement_id, question_id=answer.question_id, answer=source.text,
                resolution=answer.resolution,
            ))
        return ClarificationHistory(self.sources + tuple(added_sources), self.answers + tuple(added_answers))
