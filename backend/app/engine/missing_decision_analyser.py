"""Map classified client statements to applicable SRS decisions and report gaps."""

import re
import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256

from ..config.categories import Category, CategoryRule, ProjectContext, category_rules
from ..config.decision_rules import DECISIONS
from ..config.feature_rules import PAYMENT_IMPLEMENTATION, functional_decision, standalone_implementation_choice
from ..config.technology_choices import technology_selection
from ..schemas.analysis import (
    Clarification, PriorityAssignment, PrioritySource, Requirement, RequirementStatus, ScopePriority, Source,
)
from ..schemas.extraction import CandidateBasis, CandidateQuote, RequirementCandidate
from .ambiguity_detector import (
    ANSWER_RECONCILIATION_REASON, NEGATION, TENTATIVE, database_exclusion, database_selection, database_value,
    deadline_values, integration_choice, milestone_dates,
    numeric_dimension,
)
from .decision_grounding import atomic_candidates, implementation_only_warning, independently_routed_action
from .conflict_reconciliation import instruction
from .evidence_validator import decision_passages, enclosing_clause, index_sources, validate_evidence
from .functional_groups import CORE_ID, group_core_decisions, is_core_id
from .requirement_classifier import (
    DIRECT_SUPPORT_REASON, classify_candidate, classify_missing_decision,
)
from .requirement_metadata import requirement_facet
from .semantic_context import application_data_passage
from .source_assertions import (
    DECISION_SUMMARY, MEASURED_RESPONSE, audited_commitment, corroborated_decision, headed_section_regions,
    equivalent_deliverable, explicit_source_assertion,
    is_reference_passage, named_project_owner, required_pages_evidence,
)

WEB_PROJECT = re.compile(r"\b(?:website|web site|web page|portfolio|landing page|online store|e[- ]commerce)\b", re.I)
INTERFACE = re.compile(r"\b(?:dashboard|portal|user interface|mobile app(?:lication)?|web app|admin panel)\b", re.I)
COMMERCE = re.compile(
    rf"\b(?:e[- ]commerce|online (?:store|shop|payments?)|card payments?|"
    rf"checkout (?:page|flow|process)|shopping cart|payment processing|{PAYMENT_IMPLEMENTATION})\b", re.I,
)
SLOT_PREFIX = "decision:"
SINGLE_CHOICE_SLOTS = {"payment_provider", "delivery_deadline", "budget"}
logger = logging.getLogger("uvicorn.error.briefready.classification")
APPLICATION_SLOTS = {"core_functionality", "payment_functionality"}
SPECIFIC_FIRST = {
    Category.OBJECTIVE_SCOPE: ("scope", "project_objective"),
    Category.DELIVERABLES: ("required_pages", "deliverables"),
    Category.FUNCTIONAL_FEATURES: ("payment_functionality", "core_functionality"),
    Category.RESPONSIBILITIES_CONTENT: ("content_owner", "responsibility_owner"),
    Category.CONSTRAINTS_INTEGRATIONS: ("payment_provider", "constraints_or_integrations"),
}


@dataclass(frozen=True)
class DecisionAnalysis:
    requirements: tuple[Requirement, ...]
    categories: tuple[CategoryRule, ...]
    incomplete: bool = False
    supported_candidates: int = 0
    recovered_decisions: int = 0
    unsupported_candidates: int = 0
    coverage_limited: bool = False
    source_incomplete: bool = False

    @property
    def blocker_ids(self) -> tuple[str, ...]:
        return tuple(
            item.id for item in self.requirements
            if item.critical and item.status != RequirementStatus.CONFIRMED
        )


def infer_project_context(sources: Sequence[Source]) -> ProjectContext:
    text = "\n".join(source.text for source in sources)
    clauses = [source.text[start:end].strip() for source in sources
               for start, end in decision_passages(source.text)]
    project_clauses = [clause for clause in clauses
                       if not application_data_passage(clause) and not is_reference_passage(clause)]
    audited_categories = {commitment.category for clause in project_clauses if (commitment := audited_commitment(clause))}
    project_text = "\n".join(project_clauses)
    web = bool(WEB_PROJECT.search(text))
    return ProjectContext(
        has_user_interface=web or bool(INTERFACE.search(text)),
        has_constraints_or_integrations=bool(Category.CONSTRAINTS_INTEGRATIONS in audited_categories or
                                             DECISIONS["constraints_or_integrations"].cue.search(project_text) or
                                             requirement_facet(text) or any(integration_choice(line) for line in project_clauses)),
        is_commerce=any(
            functional_decision(clause) == "payment_functionality"
            or (COMMERCE.search(clause) and not NEGATION.search(clause) and not TENTATIVE.search(clause))
            for clause in project_clauses
        ),
        budget_relevant=bool(Category.BUDGET in audited_categories or DECISIONS["budget"].cue.search(project_text)),
        needs_content=web or bool(DECISIONS["content_owner"].cue.search(project_text)),
        needs_page_list=web,
    )


def _normalise(text: str) -> str:
    return " ".join(re.findall(r"\w+|[^\w\s]", text.casefold())).rstrip(" .!?")


def _candidate_key(candidate: RequirementCandidate) -> str:
    return _normalise(candidate.statement) or candidate.statement.casefold()


def _deduplicate_milestones(requirements: list[Requirement]) -> list[Requirement]:
    """Keep the combined schedule ID and preserve evidence for its exact component rows."""
    schedules = [
        (index, dates) for index, item in enumerate(requirements)
        if item.category == Category.TIMELINE and item.status == RequirementStatus.CONFIRMED
        and (dates := milestone_dates(item.requirement)) and len(dates) > 1
        and all(len(values) == 1 for values in dates.values())
    ]
    redundant = set()
    for index, item in enumerate(requirements):
        if (item.category != Category.TIMELINE or item.status != RequirementStatus.CONFIRMED
                or not item.id.startswith("extracted:timeline:") or not item.evidence):
            continue
        dates = milestone_dates(item.requirement)
        if len(dates) != 1:
            continue
        scope, values = next(iter(dates.items()))
        for target, schedule_dates in schedules:
            schedule = requirements[target]
            # Scope and dates alone cannot distinguish "by" from "on".
            # Require a verbatim component inside a verified schedule span.
            if schedule_dates.get(scope) != values or not any(
                part.source_id == whole.source_id and whole.start <= part.start < part.end <= whole.end
                and part.quote.strip().rstrip(".!") == item.requirement.strip().rstrip(".!")
                for part in item.evidence for whole in schedule.evidence
            ):
                continue
            evidence = list({(span.source_id, span.start, span.end): span
                             for span in [*schedule.evidence, *item.evidence]}.values())
            requirements[target] = schedule.model_copy(update={"evidence": evidence})
            redundant.add(index)
            break
    return [item for index, item in enumerate(requirements) if index not in redundant]


def _slot(candidate: RequirementCandidate, slots: tuple[str, ...], passages: Sequence[str]) -> str | None:
    if numeric_dimension(candidate.category, candidate.statement) != "primary":
        return None
    ordered = SPECIFIC_FIRST.get(candidate.category, slots)
    supported = [key for key in ordered if key in slots and any(
        (key in APPLICATION_SLOTS or not application_data_passage(text))
        and (required_pages_evidence(text) if key == "required_pages" else DECISIONS[key].cue.search(text))
        for text in passages
    )]
    return next((key for key in supported if DECISIONS[key].cue.search(candidate.statement)),
                supported[0] if len(supported) == 1 else None)


def _mentions(sources: Sequence[Source], key: str, sibling_slots: tuple[str, ...]):
    if key == "core_functionality":
        # A payment decision alone does not establish the complete core feature set.
        excluded = "payment_functionality"
    elif key != "constraints_or_integrations":
        ordered = next((order for order in SPECIFIC_FIRST.values() if key in order), ())
        excluded = ordered[0] if len(ordered) > 1 and key == ordered[1] else None
    else:
        excluded = None
    for source in sources:
        for start, end in decision_passages(source.text):
            clause = source.text[start:end].strip()
            if is_reference_passage(clause):
                continue
            if key not in APPLICATION_SLOTS and application_data_passage(clause):
                continue
            if key in ("core_functionality", "payment_functionality"):
                primary = functional_decision(clause)
                if primary:
                    if primary == key:
                        yield CandidateQuote(source_id=source.source_id, quote=clause)
                    continue
            if key == "constraints_or_integrations" and (requirement_facet(clause) or database_selection(clause)):
                yield CandidateQuote(source_id=source.source_id, quote=clause)
                continue
            if not (required_pages_evidence(clause) if key == "required_pages" else DECISIONS[key].cue.search(clause)):
                continue
            if key == "delivery_deadline" and numeric_dimension(Category.TIMELINE, clause) != "primary":
                continue
            if key == "budget" and numeric_dimension(Category.BUDGET, clause) != "primary":
                continue
            if excluded in sibling_slots and DECISIONS[excluded].cue.search(clause):
                continue
            yield CandidateQuote(source_id=source.source_id, quote=clause)


def _assertion(category: Category, citation: CandidateQuote) -> RequirementCandidate:
    return RequirementCandidate(category=category, statement=citation.quote, basis=CandidateBasis.EXPLICIT,
                                evidence=[citation], ambiguity=None, potential_conflict=None)


def _confirmed_or_unclear(requirements: Sequence[Requirement]) -> Requirement:
    first = requirements[0]
    if len(requirements) == 1:
        return first
    reasons = dict.fromkeys(item.reason for item in requirements)
    unclear = any(item.status == RequirementStatus.UNCLEAR for item in requirements)
    spans = {
        (span.source_id, span.start, span.end): span
        for item in requirements for span in item.evidence
    }
    statements = {_normalise(item.requirement): item.requirement for item in requirements}
    priorities = {item.scope_priority.value for item in requirements if item.scope_priority}
    owners = {owner for item in requirements if (owner := named_project_owner(item.requirement))}
    if ((first.id.removeprefix(SLOT_PREFIX) in SINGLE_CHOICE_SLOTS and len(statements) > 1)
            or (first.id == f"{SLOT_PREFIX}responsibility_owner" and len(owners) > 1)):
        unclear = True
        reasons[ANSWER_RECONCILIATION_REASON] = None

    return first.model_copy(update={
        "requirement": " / ".join(statements[key] for key in sorted(statements)),
        "evidence": list(spans.values()),
        "status": RequirementStatus.UNCLEAR if unclear else RequirementStatus.CONFIRMED,
        "reason": " ".join(reasons),
        "scope_priority": next((item.scope_priority for item in requirements if item.scope_priority), None)
        if len(statements) == len(priorities) == 1 else None,
    })


def _reference_only_summary(key: str, item: Requirement, confirmed: set) -> bool:
    if (item.status != RequirementStatus.UNCLEAR or item.requirement != DECISIONS[key].title
            or not item.evidence
            or re.search(r"contradict|tentative|undecided|condition|conflict", item.reason, re.I)):
        return False
    for span in item.evidence:
        text = span.quote.strip().lstrip("-*• ")
        if (span.source_id, span.start, span.end) in confirmed or application_data_passage(text):
            continue
        if key == "acceptance_criteria" and (
            re.fullmatch(r"acceptance (?:criteria|tests)\s*:?", text, re.I)
            or re.search(r"\b(?:approval|sign.off)\b.+\b(?:verify|verifying|review|reviewing)\b", text, re.I)
        ):
            continue
        if key == "budget" and re.fullmatch(r"(?:project )?budget\s*:?", text, re.I):
            continue
        if key == "constraints_or_integrations" and (
            (audited_commitment(text) is not None and audited_commitment(text).category == Category.BUDGET)
            or re.match(r"^(?:the )?(?:development |project )?team must deliver\b", text, re.I)
        ):
            continue
        return False
    return True


def _separate_constraints(requirements: Sequence[Requirement], sources: dict[str, Source]) -> list[Requirement]:
    """Keep grounded quality targets and prerequisites out of a combined tech decision."""
    conventional = []
    providers: dict[str, list[Requirement]] = defaultdict(list)
    facets: dict[str, list[Requirement]] = defaultdict(list)
    for item in requirements:
        if item.facet:
            facets[_normalise(item.requirement)].append(item)
        elif choice := integration_choice(item.requirement):
            providers[choice[0]].append(item)
        elif choice := technology_selection(item.requirement):
            providers[choice[0]].append(item)
        else:
            conventional.append(item)

    result = [_confirmed_or_unclear(conventional)] if conventional else []
    for role, entries in sorted(providers.items()):
        choice = _confirmed_or_unclear(entries)
        digest = sha256(role.encode("utf-8")).hexdigest()[:24]
        result.append(choice.model_copy(update={"id": f"extracted:constraints_integrations:provider-{digest}"}))
    source_order = {identifier: index for index, identifier in enumerate(sources)}
    ordered = sorted(facets.items(), key=lambda group: min(
        (source_order[span.source_id], span.start, group[0]) for item in group[1] for span in item.evidence
    ))
    for text, entries in ordered:
        item = _confirmed_or_unclear(entries)
        digest = sha256(text.encode("utf-8")).hexdigest()[:24]
        result.append(item.model_copy(update={"id": f"extracted:{item.category.value}:{digest}"}))
    return result


def analyse_missing_decisions(
    candidates: Sequence[RequirementCandidate],
    sources: Sequence[Source],
    *,
    context: ProjectContext | None = None,
    clarifications: Sequence[Clarification] = (),
) -> DecisionAnalysis:
    source_index = index_sources(sources)
    categories = category_rules(context if context is not None else infer_project_context(sources))
    slots = {rule.category: rule.required_decisions for rule in categories}
    grouped: dict[str, list[Requirement]] = defaultdict(list)
    linked_core: dict[str, list[Requirement]] = defaultdict(list)
    linked_slots = {
        answer.source_id: answer.requirement_id.removeprefix(SLOT_PREFIX)
        for answer in clarifications if answer.requirement_id.startswith(SLOT_PREFIX)
    }
    passages = [source.text[start:end].strip() for source in sources for start, end in decision_passages(source.text)]
    grounded_candidates = []
    # Audit source passages independently of the provider. Feed recoveries through
    # the same classifier and provenance checks as the provider's candidates.
    source_audit = {
        (source.source_id, text): commitment
        for source in sources for start, end in decision_passages(source.text)
        if (text := source.text[start:end].strip()) and not application_data_passage(text)
        and (commitment := audited_commitment(text)) is not None
    }
    directly_cited = {(quote.source_id, _normalise(quote.quote.lstrip("-*• "))) for candidate in candidates
                      if candidate.basis == CandidateBasis.EXPLICIT for quote in candidate.evidence
                      if _normalise(quote.quote.lstrip("-*• ")) == _normalise(candidate.statement.lstrip("-*• "))}
    recoveries = [
        _assertion(commitment.category, CandidateQuote(source_id=source_id, quote=text))
        for (source_id, text), commitment in source_audit.items()
        if (source_id, _normalise(text.lstrip("-*• "))) not in directly_cited
    ]
    recovered_ids = {id(candidate) for candidate in recoveries}
    acceptance_regions = {source.source_id: tuple(headed_section_regions(
        source.text, "acceptance (?:criteria|tests)|definition of done",
    )) for source in sources}
    objective_regions = {source.source_id: tuple(headed_section_regions(
        source.text, "project objectives?|project goals?",
    )) for source in sources}
    skipped = defaultdict(int)
    transitions = defaultdict(int)
    misrouted_summaries = defaultdict(int)
    supported = recovered_count = unsupported = 0
    for candidate in (*candidates, *recoveries):
        evidence = validate_evidence(candidate.evidence, source_index)
        if not evidence or candidate.basis == CandidateBasis.INFERRED:
            skipped["inferred" if evidence else "no_evidence"] += 1
            continue
        for atomic in atomic_candidates(candidate, evidence, source_index):
            grounded_candidates.append((atomic, evidence if atomic is candidate else validate_evidence(atomic.evidence, source_index)))

    for candidate, evidence in grounded_candidates:
        is_acceptance_item = candidate.category == Category.ACCEPTANCE_CRITERIA and any(
            start <= span.start < span.end <= end
            for span in evidence for start, end in acceptance_regions[span.source_id]
        )
        if DECISION_SUMMARY.fullmatch(candidate.statement.strip()) and any(
            span.quote.strip() == candidate.statement.strip() for span in evidence
        ):
            skipped["decision_summary"] += 1
            continue
        clauses = [(span, enclosing_clause(source_index[span.source_id], span).strip()) for span in evidence]
        if all(is_reference_passage(text) for _, text in clauses):
            skipped["reference_only"] += 1
            continue
        cited = [text for _, text in clauses]
        audited = next((source_audit[(span.source_id, text)] for span, text in clauses
                        if text == candidate.statement.strip() and (span.source_id, text) in source_audit), None)
        recovered_from_source = id(candidate) in recovered_ids
        action = independently_routed_action(candidate.statement, cited)
        if candidate.category == Category.OBJECTIVE_SCOPE and any(
            candidate.statement.strip() == span.quote and start <= span.start < span.end <= end
            for span in evidence for start, end in objective_regions[span.source_id]
        ):
            action = "project_objective"
        if candidate.category == Category.FUNCTIONAL_FEATURES and (policy := instruction(candidate.statement)) and policy.scope[2] == "access_policy":
            action = "core_functionality"
        facet = requirement_facet(candidate.statement)
        if facet and any(candidate.statement.strip() == text and requirement_facet(text) == facet for text in cited):
            candidate = candidate.model_copy(update={"category": Category.CONSTRAINTS_INTEGRATIONS})
            action = "constraints_or_integrations"
        if candidate.category in (Category.FUNCTIONAL_FEATURES, Category.OBJECTIVE_SCOPE) and action is None:
            deliverable = equivalent_deliverable(candidate.statement, cited, artifact_only=candidate.category == Category.OBJECTIVE_SCOPE)
            if deliverable:
                # The fallback deliverable and the mislabeled candidate are the same source decision.
                candidate = candidate.model_copy(update={"category": Category.DELIVERABLES, "statement": deliverable})
                action = "deliverables"
        if action in slots[Category.FUNCTIONAL_FEATURES]:
            candidate = candidate.model_copy(update={"category": Category.FUNCTIONAL_FEATURES})
        if standalone_implementation_choice(candidate.statement) and all(
            standalone_implementation_choice(text) for _, text in clauses
        ):
            candidate = candidate.model_copy(update={"category": Category.CONSTRAINTS_INTEGRATIONS})
        if routed := corroborated_decision(candidate.statement, cited):
            category, decision = routed
            if decision in slots[category]:
                candidate = candidate.model_copy(update={"category": category})
                action = decision
        elif (integration_choice(candidate.statement) and any(
            candidate.statement.strip() == text.lstrip("-*• ") for text in cited
        ) and slots[Category.CONSTRAINTS_INTEGRATIONS]):
            candidate = candidate.model_copy(update={"category": Category.CONSTRAINTS_INTEGRATIONS})
            action = "constraints_or_integrations"
        if audited:
            candidate = candidate.model_copy(update={
                "category": audited.category,
                "ambiguity": candidate.ambiguity or ("The selection needs clarification." if audited.uncertain else None),
            })
            action = audited.slot
            milestones = milestone_dates(candidate.statement) if audited.category == Category.TIMELINE else {}
            if (len(milestones) > 1 and "event final deployment" in milestones and action is None
                    and not any(_mentions(sources, "delivery_deadline", slots[Category.TIMELINE]))):
                action = "delivery_deadline"
        if is_acceptance_item:
            candidate = candidate.model_copy(update={"category": Category.ACCEPTANCE_CRITERIA})
            action = "acceptance_criteria"
        application_evidence = {(span.source_id, span.quote) for span, text in clauses if application_data_passage(text)}
        if application_data_passage(candidate.statement) and application_evidence:
            candidate = candidate.model_copy(update={"category": Category.FUNCTIONAL_FEATURES})
            action = "core_functionality"
        elif candidate.category != Category.FUNCTIONAL_FEATURES and application_evidence:
            # A model can cite an application field alongside a project assertion.
            # Retain only evidence that can establish the project decision.
            remaining = [quote for quote in candidate.evidence if (quote.source_id, quote.quote) not in application_evidence]
            if not remaining:
                unsupported += 1
                for key in slots[candidate.category]:
                    if candidate.statement.strip().casefold() == DECISIONS[key].title.casefold():
                        misrouted_summaries[f"{SLOT_PREFIX}{key}"] += 1
                continue
            candidate = candidate.model_copy(update={"evidence": remaining})
            evidence = validate_evidence(remaining, source_index)
            clauses = [(span, text) for span, text in clauses if (span.source_id, span.quote) not in application_evidence]
            cited = [text for _, text in clauses]
        available = slots[candidate.category]
        if not available:
            skipped["inapplicable"] += 1
            continue
        key = action if audited or action in available else _slot(candidate, available, [span.quote for span in evidence])
        if key is None:
            linked = {linked_slots.get(span.source_id) for span in evidence}
            matching = [slot for slot in available if slot in linked]
            if len(matching) == 1:
                key = matching[0]

        linked_ids = {f"{SLOT_PREFIX}{linked_slots.get(span.source_id, '')}" for span in evidence}
        core_target = next(iter(linked_ids)) if len(linked_ids) == 1 else ""
        answers_core = (is_core_id(core_target) and candidate.category == Category.FUNCTIONAL_FEATURES
                        and action != "payment_functionality" and key != "payment_functionality")
        if answers_core:
            identifier = core_target
            key = "core_functionality"
        elif key:
            identifier = f"{SLOT_PREFIX}{key}"
        else:
            stable_key = _candidate_key(candidate)
            scope = numeric_dimension(candidate.category, candidate.statement)
            if scope not in ("primary", "policy"):
                stable_key = scope
            digest = sha256(stable_key.encode("utf-8")).hexdigest()[:24]
            identifier = f"extracted:{candidate.category.value}:{digest}"
        if implementation_only_warning(candidate, key, cited, passages):
            update = {"ambiguity": None, "ambiguity_scope": None}
            # The open choice is still found separately from its own source clause.
            # Keep any evidence that could bear on the capability or a contradiction.
            if candidate.potential_conflict is None:
                standalone_choices = set()
                retained = set()
                for span, text in clauses:
                    target = standalone_choices if standalone_implementation_choice(text) else retained
                    target.add((span.source_id, span.quote))
                separate = standalone_choices - retained
                update["evidence"] = [quote for quote in candidate.evidence if (quote.source_id, quote.quote) not in separate]
            candidate = candidate.model_copy(update=update)
        requirement = classify_candidate(
            candidate, sources, requirement_id=identifier, clarifications=clarifications,
            critical=bool(key and DECISIONS[key].critical),
        )
        if audited and audited.exclusion:
            requirement = requirement.model_copy(update={"scope_priority": PriorityAssignment(
                value=ScopePriority.OUT_OF_SCOPE, source=PrioritySource.REQUEST,
            )})
        if DIRECT_SUPPORT_REASON in requirement.reason:
            if key is None:
                unsupported += 1
                continue
            recovered = None
            if candidate.ambiguity is None and candidate.ambiguity_scope is None and candidate.potential_conflict is None:
                for span in evidence:
                    passage = enclosing_clause(source_index[span.source_id], span).strip()
                    if not explicit_source_assertion(key, passage):
                        continue
                    if key == "delivery_deadline" and deadline_values(candidate.statement) != deadline_values(passage):
                        continue
                    grounded = _assertion(candidate.category, CandidateQuote(source_id=span.source_id, quote=passage))
                    checked = classify_candidate(grounded, sources, requirement_id=identifier,
                                                 clarifications=clarifications, critical=DECISIONS[key].critical)
                    if checked.status == RequirementStatus.CONFIRMED:
                        recovered = checked
                        break
            # Surface the supported decision topic without repeating an unsupported detail.
            requirement = recovered or requirement.model_copy(update={"requirement": DECISIONS[key].title})
            if recovered:
                recovered_count += 1
            else:
                unsupported += 1
        elif recovered_from_source:
            recovered_count += 1
        else:
            supported += 1
        transitions[requirement.status.value] += 1
        (linked_core if answers_core else grouped)[identifier].append(requirement)

    requirements = []
    for category in categories:
        for key in category.required_decisions:
            decision = DECISIONS[key]
            identifier = f"{SLOT_PREFIX}{key}"
            if identifier == CORE_ID and identifier in grouped:
                for core_id, alternatives in group_core_decisions(grouped.pop(CORE_ID), source_index):
                    linked = linked_core.pop(core_id, [])
                    selected = _confirmed_or_unclear(linked or alternatives)
                    requirements.append(selected.model_copy(update={"id": core_id}))
                continue
            if identifier == CORE_ID and identifier in linked_core:
                requirements.append(_confirmed_or_unclear(linked_core.pop(identifier)))
                continue
            if identifier in grouped:
                matched = grouped.pop(identifier)
                if key in {"acceptance_criteria", "budget", "delivery_deadline", "constraints_or_integrations"}:
                    confirmed_spans = {(span.source_id, span.start, span.end) for item in matched
                                       if item.status == RequirementStatus.CONFIRMED for span in item.evidence}
                    if confirmed_spans:
                        retained = [item for item in matched if not _reference_only_summary(key, item, confirmed_spans)]
                        unsupported -= sum(DIRECT_SUPPORT_REASON in item.reason for item in matched if item not in retained)
                        matched = retained
                if key == "constraints_or_integrations":
                    cited = {(span.source_id, span.quote) for item in matched for span in item.evidence}
                    for citation in _mentions(sources, key, category.required_decisions):
                        if ((database_selection(citation.quote) or MEASURED_RESPONSE.fullmatch(citation.quote.strip()))
                                and (citation.source_id, citation.quote) not in cited):
                            matched.append(classify_candidate(
                                _assertion(category.category, citation), sources, requirement_id=identifier,
                                clarifications=clarifications, critical=decision.critical,
                            ))
                            recovered_count += 1
                    requirements.extend(_separate_constraints(matched, source_index))
                else:
                    requirements.append(_confirmed_or_unclear(matched))
                continue

            # Source cues protect against a false Missing when extraction omitted a mention.
            citations = list(_mentions(sources, key, category.required_decisions))
            grounded = [
                classify_candidate(_assertion(category.category, citation), sources, requirement_id=identifier,
                                   clarifications=clarifications, critical=decision.critical)
                for citation in citations if (explicit_source_assertion(key, citation.quote) or
                    (key == "constraints_or_integrations"
                     and (requirement_facet(citation.quote) or database_selection(citation.quote))))
            ]
            if grounded:
                recovered_count += len(grounded)
                if identifier == CORE_ID:
                    for core_id, alternatives in group_core_decisions(grounded, source_index):
                        selected = _confirmed_or_unclear(linked_core.pop(core_id, []) or alternatives)
                        requirements.append(selected.model_copy(update={"id": core_id}))
                elif key == "constraints_or_integrations":
                    requirements.extend(_separate_constraints(grounded, source_index))
                else:
                    requirements.append(_confirmed_or_unclear(grounded))
                continue
            citations.extend(
                CandidateQuote(source_id=answer.source_id, quote=answer.answer)
                for answer in clarifications if answer.requirement_id == identifier
            )
            if citations:
                fallback = RequirementCandidate(
                    category=category.category, statement=decision.title,
                    basis=CandidateBasis.EXPLICIT, evidence=citations,
                    ambiguity="The source mentions this decision, but its details need verification.",
                    potential_conflict=None,
                )
                requirements.append(classify_candidate(
                    fallback, sources, requirement_id=identifier,
                    clarifications=clarifications, critical=decision.critical,
                ))
                continue

            requirements.append(classify_missing_decision(
                requirement_id=identifier, category=category.category, decision=decision.title,
                reason=f"{category.reason} The available sources do not state this decision.",
                critical=decision.critical,
            ))

    requirements.extend(_confirmed_or_unclear(grouped[key]) for key in sorted(grouped))
    requirements.extend(_confirmed_or_unclear(linked_core[key]) for key in sorted(linked_core))
    requirements = _deduplicate_milestones(requirements)
    merged_exclusions = {(span.source_id, span.quote) for item in requirements
                         if database_value(item.requirement) and item.status == RequirementStatus.UNCLEAR
                         for span in item.evidence if database_exclusion(span.quote)}
    requirements = [item for item in requirements if not (
        item.status == RequirementStatus.UNCLEAR and database_exclusion(item.requirement)
        and any((span.source_id, span.quote) in merged_exclusions for span in item.evidence)
    )]
    unsupported -= sum(misrouted_summaries[item.id] for item in requirements
                       if item.status == RequirementStatus.CONFIRMED and item.id in misrouted_summaries)
    represented = {(span.source_id, _normalise(span.quote.lstrip("-*• ")))
                   for item in requirements for span in item.evidence}
    audit_unrepresented = any((source_id, _normalise(text.lstrip("-*• "))) not in represented
                              for source_id, text in source_audit)
    logger.info(
        "Decision classification source_id=%s candidates=%d atomic=%d skipped=%s unsupported=%d "
        "supported=%d recovered=%d classified=%s final=%s",
        sources[0].source_id if sources else None, len(candidates), len(grounded_candidates), dict(skipped),
        unsupported, supported, recovered_count, dict(transitions),
        {status.value: sum(row.status == status for row in requirements) for status in RequirementStatus},
    )
    return DecisionAnalysis(tuple(requirements), categories, coverage_limited=audit_unrepresented, supported_candidates=supported,
                            recovered_decisions=recovered_count, unsupported_candidates=unsupported)
