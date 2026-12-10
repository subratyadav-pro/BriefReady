"""Render validated project decisions as editable Markdown and checklist records."""

import re
from collections.abc import Sequence
from html import escape

from ..config.categories import Category
from ..schemas.analysis import ChecklistItem, Question, Readiness, Requirement, RequirementStatus
from .missing_decision_analyser import SLOT_PREFIX

MARKDOWN = re.compile(r"[\\`*_{}\[\]()#+!|~]")
OVERVIEW_ID = f"{SLOT_PREFIX}project_objective"
SECTIONS = (
    ("Objectives and scope", (Category.OBJECTIVE_SCOPE,)),
    ("Confirmed functional requirements", (Category.FUNCTIONAL_FEATURES,)),
    ("Design and technical requirements", (Category.DESIGN_UX, Category.CONSTRAINTS_INTEGRATIONS)),
    ("Timeline", (Category.TIMELINE,)),
    ("Budget", (Category.BUDGET,)),
    ("Deliverables", (Category.DELIVERABLES,)),
    ("Responsibilities and content", (Category.RESPONSIBILITIES_CONTENT,)),
    ("Acceptance criteria", (Category.ACCEPTANCE_CRITERIA,)),
)
OPTIONAL_SECTIONS = {"Timeline", "Budget"}


def _inline(text: str) -> str:
    return MARKDOWN.sub(lambda match: "\\" + match[0], escape(" ".join(text.split()), quote=False))


def _ordered_unique(requirements: Sequence[Requirement]) -> list[Requirement]:
    indexed: dict[str, Requirement] = {}
    for requirement in sorted(requirements, key=lambda item: item.id):
        previous = indexed.get(requirement.id)
        if previous is None:
            indexed[requirement.id] = requirement
        elif (previous.category, previous.status, previous.requirement) == (
            requirement.category, requirement.status, requirement.requirement
        ):
            continue
        elif previous.status == RequirementStatus.CONFIRMED:
            indexed[requirement.id] = (
                requirement if requirement.status != RequirementStatus.CONFIRMED else
                previous.model_copy(update={
                    "status": RequirementStatus.UNCLEAR,
                    "reason": "Multiple versions of this requirement need reconciliation.",
                })
            )
    return list(indexed.values())


def _reference(identifier: str) -> str:
    text = " ".join(identifier.split())
    longest = max((len(match[0]) for match in re.finditer(r"`+", text)), default=0)
    fence = chr(96) * (longest + 1)
    return f"{fence} {text} {fence}"


def _item(requirement: Requirement) -> str:
    return f"{_inline(requirement.requirement)} ({_reference(requirement.id)})"


def _section(lines: list[str], heading: str, items: Sequence[str], empty: str) -> None:
    lines.extend(("", f"## {heading}", ""))
    lines.extend(f"- {text}" for text in items)
    if not items:
        lines.append(empty)


def generate_project_brief(
    requirements: Sequence[Requirement], questions: Sequence[Question], readiness: Readiness,
) -> str:
    ordered = _ordered_unique(requirements)
    by_id = {requirement.id: requirement for requirement in ordered}
    relevant = {row.category for row in readiness.categories if row.applicable}
    confirmed = [item for item in ordered if item.status == RequirementStatus.CONFIRMED]
    overview = by_id.get(OVERVIEW_ID)
    lines = ["# Project brief", "", "## Project overview", ""]
    lines.append(
        _item(overview)
        if overview and overview.status == RequirementStatus.CONFIRMED
        else "The project objective is pending confirmation."
    )
    for title, categories in SECTIONS:
        if title in OPTIONAL_SECTIONS and relevant.isdisjoint(categories):
            continue
        items = [_item(item) for item in confirmed if item.category in categories and item.id != OVERVIEW_ID]
        _section(lines, title, items, "No confirmed decisions recorded for this section.")

    unresolved = {item.id: item for item in ordered if item.status != RequirementStatus.CONFIRMED}
    blockers = [unresolved[identifier] for identifier in dict.fromkeys(readiness.blocker_ids)
                if identifier in unresolved]
    blocker_ids = {item.id for item in blockers}

    def pending_line(item: Requirement) -> str:
        return f"**{item.status.value.capitalize()}**: {_item(item)}. {_inline(item.reason)}"

    _section(lines, "Unresolved decisions",
             [pending_line(item) for item in unresolved.values() if item.id not in blocker_ids],
             "No non-blocking unresolved decisions recorded.")
    _section(lines, "Critical blockers", [pending_line(item) for item in blockers], "No critical blockers recorded.")

    question_lines = {}
    for question in questions:
        if question.requirement_id in unresolved:
            question_lines.setdefault(
                question.requirement_id,
                f"{_inline(question.text)} ({_reference(question.requirement_id)})",
            )
    _section(lines, "Clarification questions", list(question_lines.values()), "No open clarification questions.")
    return "\n".join(lines) + "\n"


def generate_deliverables_checklist(requirements: Sequence[Requirement]) -> list[ChecklistItem]:
    entries = []
    seen = set()
    for item in _ordered_unique(requirements):
        if item.category != Category.DELIVERABLES:
            continue
        text = " ".join(item.requirement.split())
        key = (item.status, text.casefold().rstrip(".!?"))
        if key in seen:
            continue
        seen.add(key)
        label = "Confirmed" if item.status == RequirementStatus.CONFIRMED else f"Pending ({item.status.value})"
        entries.append(ChecklistItem(requirement_id=item.id, text=f"{label}: {text}"))
    return entries
