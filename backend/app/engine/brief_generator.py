"""Render validated project decisions as editable Markdown and checklist records."""

import re
from collections import defaultdict
from collections.abc import Sequence
from html import escape

from ..config.categories import Category
from ..schemas.analysis import ChecklistItem, Question, Readiness, Requirement, RequirementStatus, ScopePriority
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
TARGET_USERS = re.compile(r"^(?:(?:the )?(?:system|website|application|app|platform) (?:will serve|is for)|target users\s*:)", re.I)
PROJECT_TITLE = re.compile(r"^(?:project (?:title|name))\s*:\s*(.+?)\s*$", re.I)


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
    *, revision: int | None = None, complete: bool = True,
) -> str:
    ordered = _ordered_unique(requirements)
    by_id = {requirement.id: requirement for requirement in ordered}
    relevant = {row.category for row in readiness.categories if row.applicable}
    confirmed = [item for item in ordered if item.status == RequirementStatus.CONFIRMED]
    overview = by_id.get(OVERVIEW_ID)
    lines = ["# Project brief"]
    if revision is not None:
        lines.extend(("", f"**Document revision:** {revision}"))
        if complete and readiness.score is not None:
            lines.append(f"**Project readiness:** {readiness.score}% ({readiness.resolved_categories} of {readiness.total_applicable_categories} applicable topics resolved)")
        elif not complete:
            lines.append("**Project readiness:** Pending verification")
    for item in confirmed:
        if title := PROJECT_TITLE.fullmatch(item.requirement):
            lines.extend(("", f"**Project name:** {_inline(title[1])} ({_reference(item.id)})"))
            break
    lines.extend(("", "## Project overview", "", "### Executive summary", ""))
    lines.append(
        _item(overview)
        if overview and overview.status == RequirementStatus.CONFIRMED
        else "The project objective is pending confirmation."
    )
    audiences = [item for item in confirmed if item.id == "decision:target_users" or TARGET_USERS.match(item.requirement)]
    if audiences:
        _section(lines, "Target users", [_item(item) for item in audiences], "")
    for title, categories in SECTIONS:
        if title in OPTIONAL_SECTIONS and relevant.isdisjoint(categories):
            continue
        entries = [item for item in confirmed
                   if item.category in categories and item.id != OVERVIEW_ID and item not in audiences]
        if title in {"Objectives and scope", "Design and technical requirements", "Deliverables"} and entries:
            lines.extend(("", f"## {title}", ""))
            if title == "Objectives and scope":
                groups = (
                    ("Scope", [item for item in entries if not item.scope_priority or item.scope_priority.value != ScopePriority.OUT_OF_SCOPE]),
                    ("Exclusions", [item for item in entries if item.scope_priority and item.scope_priority.value == ScopePriority.OUT_OF_SCOPE]),
                )
            elif title == "Design and technical requirements":
                groups = (
                    ("User interface", [item for item in entries if item.category == Category.DESIGN_UX]),
                    ("Non-functional requirements", [item for item in entries if item.facet]),
                    ("Technical architecture and stack", [item for item in entries
                     if item.category == Category.CONSTRAINTS_INTEGRATIONS and not item.facet]),
                )
            else:
                groups = (
                    ("Required pages", [item for item in entries if item.id == "decision:required_pages"]),
                    ("Handover items", [item for item in entries if item.id != "decision:required_pages"]),
                )
            for heading, group in groups:
                if group:
                    lines.extend(("", f"### {heading}", "", *(f"- {_item(item)}" for item in group)))
            continue
        items = [_item(item) for item in entries]
        _section(lines, title, items, "No confirmed decisions recorded for this section.")

    pending: dict[tuple[Category, RequirementStatus, str, str], list[Requirement]] = defaultdict(list)
    for item in ordered:
        if item.status != RequirementStatus.CONFIRMED:
            title = " ".join(item.requirement.casefold().split()).rstrip(".!?")
            reason = " ".join(item.reason.casefold().split()).rstrip(".!?")
            pending[item.category, item.status, title, reason].append(item)

    questions_by_id: dict[str, list[str]] = defaultdict(list)
    for question in questions:
        questions_by_id[question.requirement_id].append(_inline(question.text))

    blocker_order = {identifier: index for index, identifier in enumerate(readiness.blocker_ids)}
    unresolved_lines = []
    blocker_lines = []
    for group in pending.values():
        item = group[0]
        refs = " ".join(f"({_reference(entry.id)})" for entry in group)
        prompts = dict.fromkeys(prompt for entry in group for prompt in questions_by_id[entry.id])
        next_step = " ".join(prompts) or _inline(item.reason)
        line = f"**{item.status.value.capitalize()}**: {_inline(item.requirement)} {refs}. {next_step}"
        priority = min((blocker_order[entry.id] for entry in group if entry.id in blocker_order), default=None)
        if priority is None:
            unresolved_lines.append(line)
        else:
            blocker_lines.append((priority, line))

    _section(lines, "Critical blockers", [line for _, line in sorted(blocker_lines)], "No critical blockers recorded.")
    _section(lines, "Unresolved decisions", unresolved_lines, "No non-blocking unresolved decisions recorded.")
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
