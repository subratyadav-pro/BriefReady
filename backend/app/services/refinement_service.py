"""Reconcile current extraction with authenticated session history and user edits."""

from collections import defaultdict
from collections.abc import Sequence
import re

from ..config.categories import Category, category_rules
from ..config.decision_rules import DECISIONS
from ..config.feature_rules import FEATURE_CONDITION, IMPLEMENTATION_SUBJECT, OPEN_CHOICE
from ..config.settings import Settings
from ..engine.ambiguity_detector import (
    ANSWER_RECONCILIATION_REASON, CALENDAR_DATE, CONTRADICTION_REASON, MONEY, NEGATION, SUPERSEDES, TENTATIVE, VAGUE,
    database_selection, deadline_values,
)
from ..engine.clarification_history import ClarificationHistory
from ..engine.clarification_question_generator import conflict_options, payment_provider_choice
from ..engine.conflict_reconciliation import instruction
from ..engine.evidence_validator import index_sources, validate_evidence
from ..engine.functional_groups import core_child_id, is_core_id
from ..engine.missing_decision_analyser import SLOT_PREFIX, DecisionAnalysis, infer_project_context
from ..engine.requirement_classifier import DIRECT_SUPPORT_REASON, OPPOSITE_STATEMENT_REASON, classify_candidate
from ..engine.requirement_metadata import explicit_priority
from ..schemas.analysis import (
    Analysis, Clarification, ConflictResolution, Origin, PriorityAssignment, PrioritySource,
    Question, Requirement, RequirementStatus, ReviewStatus,
)
from ..schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate
from ..schemas.requests import RefineRequest, RequirementEdit
from .analysis_service import (
    AI_UNAVAILABLE_WARNING, COVERAGE_WARNING, INCOMPLETE_WARNING, LOCAL_ANALYSIS_WARNING,
    assemble_analysis, build_decisions, starter_kind,
)
from .llm_provider import LLMProvider

OPEN_INTEGRATION = re.compile(rf"(?:the\s+)?(?P<topic>{IMPLEMENTATION_SUBJECT})\s+{OPEN_CHOICE}[.!]?", re.I)
INTEGRATION_ANSWER = re.compile(
    rf"use\s+(?P<value>[\w][\w -]{{1,85}}?)\s+(?:as|for)\s+(?:(?:the|our)\s+)?"
    rf"(?P<topic>{IMPLEMENTATION_SUBJECT})[.!]?", re.I,
)
OPEN_INTEGRATION_VALUE = re.compile(r"^(?:an?|any|some)\b|\b(?:or|and|suitable|preferred|whatever|undecided|unspecified)\b", re.I)
UNCHANGED_SCOPE = re.compile(r"(?<=\.)\s+Keep (?:the )?(?:current )?scope unchanged\.?$", re.I)
TECHNOLOGY = re.compile(
    r"Use (?P<value>[A-Za-z][\w.+#-]*(?: [A-Za-z][\w.+#-]*){0,2}) for (?:the )?"
    r"(?P<topic>frontend|backend|frontend framework|backend framework|database)[.!]?", re.I,
)
OWNER = re.compile(
    r"(?:Project owner:\s*(?P<label>[^.!?;:]{1,65})|"
    r"(?P<actor>[^.!?;:]{1,65}) (?:(?:will|must) (?:own|manage) (?:the |this )?project"
    r"(?: and give final approval)?|is the project owner|owns the project))[.!]?", re.I,
)
OPEN_OWNER = re.compile(rf"(?:the )?project owner(?:ship)?\s+{OPEN_CHOICE}[.!]?", re.I)
UNSPECIFIED_OWNER = re.compile(
    r"^(?:a |an |any |someone\b|anyone\b|whoever\b|the owner$)|\b(?:or|and|unassigned|unknown|undecided)\b",
    re.I,
)
AFFIRMATION = re.compile(r"(?:yes(?:,? (?:follow|keep) (?:it|that instruction))?|keep that instruction)[.!]?", re.I)
STARTER_PLATFORMS = re.compile(
    r"(?:(?:platform:\s*|run on |use )?)(?:the web|web|web browsers?|Android|iOS|iPhone|Windows|macOS|Linux)"
    r"(?:(?:, | and |, and )(?:the web|web|web browsers?|Android|iOS|iPhone|Windows|macOS|Linux))*[.!]?", re.I,
)


def _numeric_quote(answer: Clarification) -> str | None:
    """Recover a single date or currency amount, retaining its exact source wording."""
    quote = UNCHANGED_SCOPE.sub("", answer.answer.strip())
    text = re.sub(r"^correction:\s*", "", quote, flags=re.IGNORECASE)
    text = text.removesuffix(".").strip()
    if answer.requirement_id == f"{SLOT_PREFIX}delivery_deadline":
        value = re.sub(r"^(?:deliver (?:by|on)|(?:the )?(?:delivery )?deadline is)\s+", "", text, flags=re.I)
        if CALENDAR_DATE.fullmatch(value) and any(year for year, _, _ in deadline_values(value)):
            return quote
    if answer.requirement_id == f"{SLOT_PREFIX}budget":
        value = re.sub(r"^(?:(?:the )?(?:project )?budget is|budget:)\s*", "", text, flags=re.I)
        if MONEY.fullmatch(value):
            return quote
    return None


def _citations(requirement: Requirement) -> list[CandidateQuote]:
    return [CandidateQuote(source_id=source_id, quote=quote)
            for source_id, quote in dict.fromkeys((span.source_id, span.quote) for span in requirement.evidence)]


def _reclassify(
    requirement: Requirement, statement: str, history: ClarificationHistory,
    citations: list[CandidateQuote],
) -> Requirement:
    candidate = RequirementCandidate(
        category=requirement.category, statement=statement, basis=CandidateBasis.EXPLICIT,
        evidence=citations, ambiguity=None, potential_conflict=None,
    )
    return classify_candidate(
        candidate, history.sources, requirement_id=requirement.id,
        clarifications=history.answers, critical=requirement.critical,
        review_status=requirement.review_status,
    )


def _apply_edit(item: Requirement, edit: RequirementEdit, history: ClarificationHistory) -> Requirement:
    if "scope_priority" in edit.model_fields_set:
        selected = (PriorityAssignment(value=edit.scope_priority, source=PrioritySource.USER) if edit.scope_priority
                    else explicit_priority(item, index_sources(history.sources)))
        item = item.model_copy(update={"scope_priority": selected})
    if edit.proposed_text is None or edit.proposed_text == item.requirement:
        return item.model_copy(update={"review_status": edit.review_status or item.review_status})
    updated = _reclassify(item, edit.proposed_text, history, _citations(item))
    if item.status == RequirementStatus.MISSING:
        status, reason = RequirementStatus.MISSING, item.reason
    elif item.status != RequirementStatus.CONFIRMED and updated.status == RequirementStatus.CONFIRMED:
        status, reason = RequirementStatus.UNCLEAR, item.reason
    else:
        status, reason = updated.status, updated.reason
    return updated.model_copy(update={
        "status": status, "reason": reason, "origin": Origin.USER,
        "review_status": edit.review_status or ReviewStatus.EDITED,
        "scope_priority": (item.scope_priority if item.scope_priority and item.scope_priority.source == PrioritySource.USER
                           else updated.scope_priority),
    })


def _evidence_key(requirement: Requirement) -> tuple:
    return requirement.category, frozenset((span.source_id, span.start, span.end) for span in requirement.evidence)


def _grounded_words(text: str) -> tuple[str, ...]:
    return tuple(word for word in re.findall(r"\w+", text.casefold()) if word != "and")


def _includes_claim(old: Requirement, item: Requirement) -> bool:
    claim = " ".join(_grounded_words(item.requirement))
    return bool(claim and f" {claim} " in f" {' '.join(_grounded_words(old.requirement))} ")


def _same_core(old: Requirement, item: Requirement) -> bool:
    return (
        _includes_claim(old, item)
        and any(prior.source_id == span.source_id and prior.start < span.end and span.start < prior.end
                for prior in old.evidence for span in item.evidence)
    )


def _conflict(item: Requirement) -> bool:
    return any(reason in item.reason for reason in (
        CONTRADICTION_REASON, OPPOSITE_STATEMENT_REASON, ANSWER_RECONCILIATION_REASON,
    ))


def _bind_previous_ids(
    current: Sequence[Requirement], previous: Sequence[Requirement], new_answers: Sequence[Clarification],
) -> dict[str, Requirement]:
    """For supplemental requirements, reconcile unambiguous evidence-identical paraphrases."""
    by_evidence = defaultdict(list)
    for item in previous:
        if item.id.startswith("extracted:") and item.evidence:
            by_evidence[_evidence_key(item)].append(item.id)
    current_ids = {item.id for item in current}
    prior_core = {item.id: item for item in previous if is_core_id(item.id) and item.evidence}
    prior_facets = {item.id: item.facet for item in previous if item.facet}
    answer_sources = {answer.source_id: answer.requirement_id for answer in new_answers}
    linked_facets = defaultdict(list)
    for item in current:
        targets = {answer_sources.get(span.source_id) for span in item.evidence} - {None}
        if len(targets) == 1 and item.facet:
            target = targets.pop()
            if prior_facets.get(target) == item.facet:
                linked_facets[target].append(item.id)
    facet_replacements = {matches[0]: target for target, matches in linked_facets.items() if len(matches) == 1}
    renamed = {}
    for item in current:
        if item.id in facet_replacements:
            identifier = facet_replacements[item.id]
            renamed[identifier] = item.model_copy(update={"id": identifier})
            continue
        if item.id in facet_replacements.values():
            continue
        if is_core_id(item.id):
            matches = [identifier for identifier, prior in prior_core.items() if _same_core(prior, item)]
            linked = any(answer_sources.get(span.source_id) == item.id for span in item.evidence)
            if len(matches) == 1:
                identifier = matches[0]
            elif item.id in prior_core and not linked and item.status == RequirementStatus.CONFIRMED:
                # An earlier source action can be discovered on a later pass. It
                # cannot inherit the established ID of another confirmed action.
                identifier = core_child_id(item.requirement)
            else:
                identifier = item.id
            earlier = renamed.get(identifier)
            if earlier is None or not _conflict(earlier):
                renamed[identifier] = item.model_copy(update={"id": identifier})
            continue
        matches = by_evidence.get(_evidence_key(item), [])
        if item.id.startswith("extracted:") and len(matches) == 1 and matches[0] not in current_ids:
            new_id = matches[0]
            renamed[new_id] = item.model_copy(update={"id": new_id})
            current_ids.add(new_id)
        else:
            renamed[item.id] = item
    return renamed


def _structured_answer(
    item: Requirement, history: ClarificationHistory, answers: Sequence[Clarification],
) -> Requirement | None:
    """Use the latest direct date/budget answer while retaining all answers as conflict context."""
    answer = answers[-1]
    quote = _numeric_quote(answer)
    if quote is None:
        return None
    selected = _reclassify(
        item, quote, history, [CandidateQuote(source_id=answer.source_id, quote=quote)],
    )
    if selected.reason == DIRECT_SUPPORT_REASON:
        # A bare ISO date is one token but is sufficient when tied to the deadline.
        selected = selected.model_copy(update={
            "status": RequirementStatus.CONFIRMED,
            "reason": "The linked answer directly specifies this decision.",
        })
    if selected.status == RequirementStatus.UNCLEAR:
        citations = [*_citations(item), *_citations(selected), *(
            CandidateQuote(source_id=entry.source_id, quote=quote)
            for entry in answers[:-1] if (quote := _numeric_quote(entry)) is not None
        )]
        selected = selected.model_copy(update={
            "evidence": validate_evidence(citations, index_sources(history.sources)),
        })
    return selected


def _explicit_correction(
    item: Requirement, history: ClarificationHistory, latest: Clarification,
) -> Requirement | None:
    if item.category in (Category.TIMELINE, Category.BUDGET):
        return None
    key = item.id.removeprefix(SLOT_PREFIX) if item.id.startswith(SLOT_PREFIX) else ""
    rule = DECISIONS.get(key)
    if rule is None or not (SUPERSEDES.search(latest.answer) and rule.cue.search(latest.answer)):
        return None
    # Earlier answers remain part of the snapshot. Exclude them from evaluating this replacement.
    older_sources = {
        answer.source_id for answer in history.answers
        if answer.requirement_id == item.id and answer.id != latest.id
    }
    current = ClarificationHistory(
        tuple(source for source in history.sources if source.source_id not in older_sources),
        tuple(answer for answer in history.answers if answer.source_id not in older_sources),
    )
    corrected = _reclassify(item, latest.answer.strip(), current, [
        CandidateQuote(source_id=latest.source_id, quote=latest.answer),
    ])
    return corrected if corrected.status == RequirementStatus.CONFIRMED else None


def _resolve_conflict(item: Requirement, history: ClarificationHistory, answer: Clarification) -> Requirement:
    options = conflict_options(item, index_sources(history.sources)) or ()
    quote = next((span for span in options if span.quote == answer.answer), None)
    command = instruction(answer.answer.strip())
    same_scope = bool(command and any(
        prior.scope[1:4] == command.scope[1:4] for span in options if (prior := instruction(span.quote))
    ))
    direct_value = item.category in (Category.TIMELINE, Category.BUDGET) and _numeric_quote(answer) is not None
    direct_provider = item.id == "decision:payment_provider" and payment_provider_choice(answer.answer)
    if not options or not (quote or (answer.resolution == ConflictResolution.CUSTOM
                                     and (same_scope or direct_value or direct_provider))):
        reason = "The last answer didn’t give a clear replacement."
        return item if reason in item.reason else item.model_copy(update={"reason": f"{item.reason} {reason}"})

    source = next(source for source in history.sources if source.source_id == answer.source_id)
    isolation = ClarificationHistory((source,), (answer,))
    checked = _structured_answer(item, isolation, [answer]) if direct_value else None
    if checked is None:
        checked = _reclassify(item, answer.answer.strip(), isolation, [
            CandidateQuote(source_id=answer.source_id, quote=answer.answer),
        ])
    spans = [*checked.evidence, *([quote] if quote else [])]
    return checked.model_copy(update={
        "evidence": spans,
        "reason": "You chose which instruction to follow." if checked.status == RequirementStatus.CONFIRMED else checked.reason,
        "origin": Origin.USER,
    })


def _specified_integration(
    item: Requirement, current: Requirement | None, history: ClarificationHistory, answers: Sequence[Clarification],
) -> Requirement | None:
    """A linked, definite answer can fill an explicitly open implementation choice."""
    if (item.category != Category.CONSTRAINTS_INTEGRATIONS or item.status != RequirementStatus.UNCLEAR
            or not item.evidence or len(answers) != 1 or _conflict(item) or (current and _conflict(current))):
        return None
    answer = answers[0]
    text = answer.answer.strip()
    selection = INTEGRATION_ANSWER.fullmatch(text)
    if (selection is None or any(pattern.search(text) for pattern in (FEATURE_CONDITION, TENTATIVE, VAGUE))
            or OPEN_INTEGRATION_VALUE.search(selection["value"])):
        return None
    if not all((match := OPEN_INTEGRATION.fullmatch(span.quote.strip()))
               and match["topic"].casefold() == selection["topic"].casefold() for span in item.evidence):
        return None
    return _reclassify(item, text, history, [CandidateQuote(source_id=answer.source_id, quote=answer.answer)])


def _deterministic_answer(
    item: Requirement, history: ClarificationHistory, answers: Sequence[Clarification],
    question: Question | None,
) -> Requirement | None:
    latest = answers[-1]
    if latest.resolution is not None:
        return _resolve_conflict(item, history, latest)
    if all(_numeric_quote(answer) is not None for answer in answers):
        selected = _structured_answer(item, history, answers)
        # The existing pipeline still sees explicit conflicts and can reconcile their context.
        return selected if selected and not _conflict(selected) else None
    if question is None or len(answers) != 1 or _conflict(item):
        return None
    text = latest.answer.strip()
    if any(rule.search(text) for rule in (FEATURE_CONDITION, TENTATIVE, VAGUE, NEGATION)):
        return None
    quote = CandidateQuote(source_id=latest.source_id, quote=text)
    if (item.id == f"{SLOT_PREFIX}platform" and item.status == RequirementStatus.MISSING
            and starter_kind(history.sources[0].text) and STARTER_PLATFORMS.fullmatch(text)):
        selected = _reclassify(item, text, history, [quote])
        return selected if selected.status == RequirementStatus.CONFIRMED else None
    if AFFIRMATION.fullmatch(text) and question.text.endswith("Should we follow that instruction or change it?"):
        if len(item.evidence) != 1 or item.requirement.strip() != item.evidence[0].quote.strip():
            return None
        selected = _reclassify(item, item.requirement, history, [*_citations(item), quote])
    else:
        if selected := _specified_integration(item, None, history, answers):
            return selected if selected.status == RequirementStatus.CONFIRMED else None
        # A broadly worded question cannot authorize an unrelated new decision.
        topics = {match["topic"].casefold() if (match := OPEN_INTEGRATION.fullmatch(span.quote.strip())) else ""
                  for span in item.evidence}
        open_database = len(topics) == 1 and all(topic.startswith("database") for topic in topics)
        owner = OWNER.fullmatch(text) if item.id == f"{SLOT_PREFIX}responsibility_owner" else None
        owns_project = owner and not UNSPECIFIED_OWNER.search(owner["label"] or owner["actor"])
        technology = TECHNOLOGY.fullmatch(text)
        direct_tech = technology and not OPEN_INTEGRATION_VALUE.search(technology["value"])
        allowed = (owns_project and (
            item.status == RequirementStatus.MISSING
            or (item.evidence and all(OPEN_OWNER.fullmatch(span.quote.strip()) for span in item.evidence))
        )) or (
            item.category == Category.CONSTRAINTS_INTEGRATIONS
            and ((open_database and database_selection(text))
                 or (direct_tech and topics == {technology["topic"].casefold().removesuffix(" framework") + " framework"}))
        ) or (item.status == RequirementStatus.MISSING and item.id == f"{SLOT_PREFIX}constraints_or_integrations"
              and (direct_tech or database_selection(text)))
        if not allowed:
            return None
        selected = _reclassify(item, text, history, [quote])
    return selected if selected.status == RequirementStatus.CONFIRMED else None


def _refresh_answered(
    previous: Requirement, current: Requirement | None, history: ClarificationHistory, answers: Sequence[Clarification],
) -> Requirement:
    latest = answers[-1]
    if latest.resolution is not None:
        return _resolve_conflict(previous, history, latest)
    if structured := _structured_answer(previous, history, answers):
        return structured

    if corrected := _explicit_correction(previous, history, latest):
        return corrected
    if selected := _specified_integration(previous, current, history, answers):
        return selected
    if current is not None and any(span.source_id == latest.source_id for span in current.evidence):
        if (
            previous.id == f"{SLOT_PREFIX}payment_provider"
            and previous.status == current.status == RequirementStatus.CONFIRMED
            and previous.requirement.casefold() != current.requirement.casefold()
            and not SUPERSEDES.search(latest.answer)
        ):
            citations = [*_citations(previous), *_citations(current)]
            return current.model_copy(update={
                "status": RequirementStatus.UNCLEAR,
                "reason": ANSWER_RECONCILIATION_REASON,
                "evidence": validate_evidence(citations, index_sources(history.sources)),
            })
        return current

    citations = [*_citations(previous), *(
        CandidateQuote(source_id=answer.source_id, quote=answer.answer) for answer in answers
    )]
    checked = _reclassify(previous, previous.requirement, history, citations)
    return checked.model_copy(update={
        "status": RequirementStatus.UNCLEAR,
        "reason": (
            checked.reason if checked.status == RequirementStatus.UNCLEAR
            else "The latest answer needs verification before this decision can be confirmed."
        ),
    })


def _is_source_fallback(item: Requirement) -> bool:
    rule = DECISIONS.get(item.id.removeprefix(SLOT_PREFIX)) if item.id.startswith(SLOT_PREFIX) else None
    return bool(rule and item.status != RequirementStatus.CONFIRMED and item.requirement == rule.title)


def _only_reinterprets_confirmed_evidence(
    old: Requirement, candidate: Requirement, new_source_ids: frozenset[str],
) -> bool:
    if old.status != RequirementStatus.CONFIRMED:
        return False
    if _conflict(candidate):
        return False
    if candidate.status == RequirementStatus.CONFIRMED and candidate.requirement == old.requirement:
        return True
    return not any(span.source_id in new_source_ids for span in candidate.evidence)


def _reconcile(
    previous: Sequence[Requirement], current: Sequence[Requirement],
    history: ClarificationHistory, new_answers: Sequence[Clarification],
    local_updates: dict[str, Requirement],
) -> tuple[Requirement, ...]:
    fresh = _bind_previous_ids(current, previous, new_answers)
    new_source_ids = frozenset(answer.source_id for answer in new_answers)
    answers_by_id = defaultdict(list)
    for answer in new_answers:
        answers_by_id[answer.requirement_id].append(answer)

    linked_sources = defaultdict(set)
    for answer in history.answers:
        linked_sources[answer.requirement_id].add(answer.source_id)

    merged = []
    for old in previous:
        candidate = fresh.pop(old.id, None)
        answers = answers_by_id[old.id]
        prior_clarifications = linked_sources[old.id].intersection(span.source_id for span in old.evidence)
        if answers:
            # A conflict found in a mixed batch takes precedence over a locally parsed answer.
            direct = local_updates.get(old.id)
            if direct is not None and (candidate is None or not _conflict(candidate) or answers[-1].resolution):
                item = direct
            else:
                item = _refresh_answered(old, candidate, history, answers)
            if item.requirement != old.requirement or item.status != old.status:
                item = item.model_copy(update={"review_status": ReviewStatus.PENDING})
        elif (
            old.origin == Origin.USER or candidate is None or _is_source_fallback(candidate)
            or (prior_clarifications and prior_clarifications.isdisjoint(span.source_id for span in candidate.evidence))
            or _only_reinterprets_confirmed_evidence(old, candidate, new_source_ids)
        ):
            item = _carry_forward(old, history)
        elif candidate.requirement == old.requirement and candidate.status == old.status:
            item = candidate.model_copy(update={"review_status": old.review_status})
        else:
            item = candidate
        if old.scope_priority and old.scope_priority.source == PrioritySource.USER:
            item = item.model_copy(update={"scope_priority": old.scope_priority})
        merged.append(item)
    merged.extend(fresh.values())
    return tuple(merged)


def _carry_forward(old: Requirement, history: ClarificationHistory) -> Requirement:
    if old.status != RequirementStatus.CONFIRMED:
        return old
    accepted_sources = {answer.source_id for answer in history.answers if answer.requirement_id == old.id and answer.resolution}
    if any(span.source_id in accepted_sources for span in old.evidence):
        # The superseded instruction is kept in the history, outside the current resolution.
        return old
    checked = _reclassify(old, old.requirement, history, _citations(old))
    if checked.status == RequirementStatus.UNCLEAR and checked.reason != DIRECT_SUPPORT_REASON:
        return old.model_copy(update={
            "status": checked.status, "reason": checked.reason, "evidence": checked.evidence,
        })
    return old


async def refine_analysis(
    request: RefineRequest, *, settings: Settings, provider: LLMProvider | None = None,
) -> Analysis:
    previous = request.previous
    incomplete = INCOMPLETE_WARNING in previous.warnings
    coverage_limited = COVERAGE_WARNING in previous.warnings
    history = ClarificationHistory(tuple(previous.sources), tuple(previous.clarifications))
    if request.answers:
        history = history.record(request.answers, requirements=previous.requirements, questions=previous.questions)
        new_answers = history.answers[len(previous.clarifications):]
        answers_by_id = defaultdict(list)
        for answer in new_answers:
            answers_by_id[answer.requirement_id].append(answer)
        questions = {question.requirement_id: question for question in previous.questions}
        local_updates = {
            item.id: update for item in previous.requirements if item.id in answers_by_id
            and (update := _deterministic_answer(item, history, answers_by_id[item.id], questions.get(item.id))) is not None
        }
        if local_updates.keys() == answers_by_id.keys():
            recomputed = DecisionAnalysis(
                tuple(previous.requirements), category_rules(infer_project_context(history.sources)),
            )
        else:
            recomputed = await build_decisions(history, settings=settings, provider=provider)
            coverage_limited = coverage_limited or recomputed.coverage_limited
        requirements = _reconcile(
            previous.requirements, recomputed.requirements, history, new_answers, local_updates,
        )
        categories = recomputed.categories
        incomplete = incomplete or recomputed.incomplete
    else:
        requirements = tuple(previous.requirements)
        categories = category_rules(infer_project_context(history.sources))

    edits = {edit.requirement_id: edit for edit in request.edits}
    decisions = DecisionAnalysis(tuple(
        _apply_edit(item, edits[item.id], history) if item.id in edits else item for item in requirements
    ), categories, incomplete=incomplete, coverage_limited=coverage_limited)
    return assemble_analysis(
        history, decisions, analysis_id=previous.analysis_id, revision=previous.revision + 1,
        local_analysis=LOCAL_ANALYSIS_WARNING in previous.warnings,
        ai_unavailable=AI_UNAVAILABLE_WARNING in previous.warnings,
    )
