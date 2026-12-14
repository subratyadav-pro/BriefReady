"""Compute the SRS category-completion heuristic from validated decisions."""

from collections import defaultdict

from ..config.decision_rules import DECISIONS
from ..config.categories import Category
from ..schemas.analysis import CategoryReadiness, Readiness, Requirement, RequirementStatus, readiness_percentage
from .ambiguity_detector import CONTRADICTION_REASON
from .functional_groups import CORE_CHILD_PREFIX, CORE_ID
from .missing_decision_analyser import SLOT_PREFIX, DecisionAnalysis


def calculate_readiness(decisions: DecisionAnalysis) -> Readiness:
    by_id: dict[str, list[Requirement]] = defaultdict(list)
    for requirement in decisions.requirements:
        by_id[requirement.id].append(requirement)
    isolated_core = [item for item in decisions.requirements if item.id.startswith(CORE_CHILD_PREFIX)]
    constraint_details = [item for item in decisions.requirements if item.facet or
                          item.id.startswith("extracted:constraints_integrations:provider-")]

    rows = []
    for rule in decisions.categories:
        pending = []
        for key in rule.required_decisions:
            identifier = f"{SLOT_PREFIX}{key}"
            matches = by_id.get(identifier, [])
            if key == "constraints_or_integrations" and constraint_details:
                # Specific quality targets or prerequisites can cover the generic tools decision.
                if any(item.category != rule.category or item.status != RequirementStatus.CONFIRMED
                       for item in (*matches, *constraint_details)):
                    pending.append(DECISIONS[key].title)
                continue
            if (
                not matches
                or any(item.category != rule.category or item.status != RequirementStatus.CONFIRMED
                       for item in matches)
                or len({" ".join(item.requirement.casefold().split()) for item in matches}) > 1
                or (identifier == CORE_ID and any(
                    item.category != rule.category or item.status != RequirementStatus.CONFIRMED for item in isolated_core
                ))
            ):
                title = DECISIONS[key].title if key in DECISIONS else key
                pending.append(title)

        if rule.applicable and rule.category in (Category.TIMELINE, Category.BUDGET):
            pending.extend(item.requirement for item in decisions.requirements
                           if item.category == rule.category and item.id.startswith("extracted:")
                           and item.status == RequirementStatus.UNCLEAR and CONTRADICTION_REASON in item.reason)
        applicable = rule.applicable
        resolved = applicable and not pending
        reason = rule.reason
        if pending:
            reason += f" Awaiting confirmation: {', '.join(pending)}."
        elif resolved:
            reason += " All required decisions are confirmed."
        rows.append(CategoryReadiness(
            category=rule.category, applicable=applicable, resolved=resolved, reason=reason,
        ))

    resolved_count = sum(row.resolved for row in rows)
    applicable_count = sum(row.applicable for row in rows)
    return Readiness(
        resolved_categories=resolved_count,
        total_applicable_categories=applicable_count,
        score=readiness_percentage(resolved_count, applicable_count),
        categories=rows,
        blocker_ids=list(dict.fromkeys(decisions.blocker_ids)),
    )
