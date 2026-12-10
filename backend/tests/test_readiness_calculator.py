from app.config.categories import Category, CategoryRule, ProjectContext, category_rules
from app.engine.missing_decision_analyser import DecisionAnalysis
from app.engine.readiness_calculator import calculate_readiness
from app.schemas.analysis import Evidence, Origin, Requirement, RequirementStatus, ReviewStatus


def decision(key, category, status, *, critical=False, text=None):
    return Requirement(
        id=f"decision:{key}", category=category, requirement=text or key,
        status=status, critical=critical, reason="Validated candidate.",
        review_status=ReviewStatus.PENDING, origin=Origin.EXTRACTED,
        evidence=[Evidence(source_id="original", quote="x", start=0, end=1)]
        if status == RequirementStatus.CONFIRMED else [],
    )


def snapshot(context=ProjectContext(), confirmed_categories=()):
    rules = category_rules(context)
    requirements = tuple(
        decision(key, rule.category, RequirementStatus.CONFIRMED
                 if rule.category in confirmed_categories else RequirementStatus.MISSING)
        for rule in rules for key in rule.required_decisions
    )
    return DecisionAnalysis(requirements, rules)


def test_zero_percent_only_counts_applicable_categories():
    readiness = calculate_readiness(snapshot())
    assert (readiness.resolved_categories, readiness.total_applicable_categories, readiness.score) == (0, 6, 0)
    assert [row.category for row in readiness.categories] == list(Category)
    rows = {row.category: row for row in readiness.categories}
    assert not rows[Category.DESIGN_UX].applicable
    assert rows[Category.DESIGN_UX].reason == "No user interface is in scope."
    assert "Delivery deadline" in rows[Category.TIMELINE].reason


def test_all_nine_categories_resolved():
    context = ProjectContext(
        has_user_interface=True, has_constraints_or_integrations=True,
        is_commerce=True, budget_relevant=True, needs_content=True, needs_page_list=True,
    )
    readiness = calculate_readiness(snapshot(context, set(Category)))
    assert (readiness.resolved_categories, readiness.total_applicable_categories, readiness.score) == (9, 9, 100)
    assert all(row.resolved for row in readiness.categories)


def test_no_applicable_categories_returns_null():
    snapshot_ = DecisionAnalysis((), tuple(CategoryRule(category, (), "Outside scope.") for category in Category))
    readiness = calculate_readiness(snapshot_)
    assert (readiness.resolved_categories, readiness.total_applicable_categories, readiness.score) == (0, 0, None)
    assert all(not row.applicable and not row.resolved for row in readiness.categories)


def test_partial_and_half_up_rounding():
    partial = calculate_readiness(snapshot(confirmed_categories={Category.OBJECTIVE_SCOPE, Category.TIMELINE}))
    assert (partial.resolved_categories, partial.total_applicable_categories, partial.score) == (2, 6, 33)
    context = ProjectContext(has_user_interface=True, has_constraints_or_integrations=True)
    half_up = calculate_readiness(snapshot(context, {Category.TIMELINE}))
    assert (half_up.resolved_categories, half_up.total_applicable_categories, half_up.score) == (1, 8, 13)


def test_all_required_decisions_must_be_present_and_conflict_free():
    rule = CategoryRule(Category.OBJECTIVE_SCOPE, ("project_objective", "scope"), "Applicable.")
    objective = decision("project_objective", rule.category, RequirementStatus.CONFIRMED)
    only_objective = calculate_readiness(DecisionAnalysis((objective,), (rule,)))
    assert not only_objective.categories[0].resolved
    assert "Scope boundaries" in only_objective.categories[0].reason
    scope = decision("scope", rule.category, RequirementStatus.UNCLEAR).model_copy(
        update={"reason": "Unresolved contradiction."},
    )
    conflict = calculate_readiness(DecisionAnalysis((objective, scope), (rule,)))
    assert not conflict.categories[0].resolved


def test_duplicates_do_not_inflate_score_and_conflicting_versions_do_not_resolve():
    rule = CategoryRule(Category.TIMELINE, ("delivery_deadline",), "Applicable.")
    date = decision("delivery_deadline", rule.category, RequirementStatus.CONFIRMED, text="Deliver June 10.")
    duplicate = calculate_readiness(DecisionAnalysis((date, date), (rule,)))
    assert duplicate.resolved_categories == 1
    other = decision("delivery_deadline", rule.category, RequirementStatus.CONFIRMED, text="Deliver June 11.")
    assert calculate_readiness(DecisionAnalysis((date, other), (rule,))).score == 0


def test_blockers_stay_visible_even_with_100_percent_for_required_decisions():
    complete = snapshot(confirmed_categories=set(Category))
    extra = decision("supplementary", Category.TIMELINE, RequirementStatus.UNCLEAR, critical=True)
    readiness = calculate_readiness(DecisionAnalysis((*complete.requirements, extra, extra), complete.categories))
    assert readiness.score == 100
    assert readiness.blocker_ids == [extra.id]
