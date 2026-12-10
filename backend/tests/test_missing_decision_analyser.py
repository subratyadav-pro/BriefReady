import pytest

from app.config.categories import Category, ProjectContext
from app.engine.input_processor import prepare_clarification, prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.schemas.analysis import RequirementStatus
from app.schemas.extraction import RequirementCandidate


def extracted(source, quote, category, **changes):
    return RequirementCandidate.model_validate({
        "category": category,
        "statement": quote,
        "basis": "explicit",
        "evidence": [{"source_id": source.source_id, "quote": quote}],
        "ambiguity": None,
        "potential_conflict": None,
    } | changes)


def decisions(result):
    return {item.id: item for item in result.requirements}


def test_commerce_keeps_confirmed_unclear_and_missing_distinct(sample_requests):
    source = prepare_original(sample_requests["phase5-commerce"])
    result = analyse_missing_decisions([
        extracted(source, "online payments", Category.FUNCTIONAL_FEATURES),
        extracted(source, "Make it modern", Category.DESIGN_UX),
        extracted(source, "Deliver ASAP", Category.TIMELINE),
    ], [source])
    by_id = decisions(result)
    assert by_id["decision:payment_functionality"].status == RequirementStatus.CONFIRMED
    assert by_id["decision:design_expectations"].status == RequirementStatus.UNCLEAR
    assert by_id["decision:delivery_deadline"].status == RequirementStatus.UNCLEAR
    assert by_id["decision:payment_provider"].status == RequirementStatus.MISSING
    assert by_id["decision:required_pages"].status == RequirementStatus.MISSING
    assert by_id["decision:payment_provider"].evidence == []
    assert "decision:payment_provider" in result.blocker_ids
    assert "decision:delivery_deadline" in result.blocker_ids
    assert "decision:payment_functionality" not in result.blocker_ids
    assert "decision:budget" not in by_id
    assert source.text == sample_requests["phase5-commerce"]


def test_portfolio_completes_pages_and_content_without_payment_questions(sample_requests):
    source = prepare_original(sample_requests["phase5-portfolio"])
    result = analyse_missing_decisions([
        extracted(source, "Include Home, Work and Contact pages.", Category.DELIVERABLES),
        extracted(source, "The client will provide copy.", Category.RESPONSIBILITIES_CONTENT),
    ], [source])
    by_id = decisions(result)
    assert by_id["decision:required_pages"].status == RequirementStatus.CONFIRMED
    assert by_id["decision:content_owner"].status == RequirementStatus.CONFIRMED
    assert "decision:payment_provider" not in by_id
    assert "decision:payment_functionality" not in by_id


def test_management_system_applies_design_integrations_and_budget(sample_requests):
    source = prepare_original(sample_requests["phase5-management"])
    result = analyse_missing_decisions([
        extracted(source, "Users must approve stock transfers.", Category.FUNCTIONAL_FEATURES),
        extracted(source, "Integrate with the warehouse ERP.", Category.CONSTRAINTS_INTEGRATIONS),
        extracted(source, "The budget is USD 5,000.", Category.BUDGET),
    ], [source])
    by_id = decisions(result)
    for identifier in ("core_functionality", "constraints_or_integrations", "budget"):
        assert by_id[f"decision:{identifier}"].status == RequirementStatus.CONFIRMED
    assert by_id["decision:design_expectations"].status == RequirementStatus.MISSING
    assert "decision:required_pages" not in by_id
    assert "decision:payment_provider" not in by_id


def test_headless_report_marks_conditional_categories_non_applicable(sample_requests):
    source = prepare_original(sample_requests["phase5-report"])
    result = analyse_missing_decisions([], [source])
    rules = {rule.category: rule for rule in result.categories}
    for category in (Category.DESIGN_UX, Category.CONSTRAINTS_INTEGRATIONS, Category.BUDGET):
        assert not rules[category].applicable
        assert rules[category].reason
        assert not any(item.category == category for item in result.requirements)
    assert all(item.id not in ("decision:required_pages", "decision:content_owner")
               for item in result.requirements)
    assert decisions(result)["decision:deliverables"].status == RequirementStatus.UNCLEAR


def test_explicit_context_can_exclude_unrelated_extraction():
    source = prepare_original("Use a modern design for the marketing material.")
    item = extracted(source, source.text, Category.DESIGN_UX)
    result = analyse_missing_decisions([item], [source], context=ProjectContext())
    assert not any(req.category == Category.DESIGN_UX for req in result.requirements)


def test_duplicates_merge_without_discarding_evidence():
    first = prepare_original("Export orders as CSV.")
    second = prepare_clarification("Export orders as CSV.")
    a = extracted(first, first.text, Category.FUNCTIONAL_FEATURES)
    b = extracted(second, second.text, Category.FUNCTIONAL_FEATURES)
    result = analyse_missing_decisions([a, b, a], [first, second])
    matching = [req for req in result.requirements if req.id == "decision:core_functionality"]
    assert len(matching) == 1
    requirement, = matching
    assert requirement.requirement == first.text
    assert [span.source_id for span in requirement.evidence] == [first.source_id, second.source_id]


def test_missing_decision_id_survives_later_extraction():
    original = prepare_original("Build an online store.")
    missing = decisions(analyse_missing_decisions([], [original]))["decision:payment_provider"]
    updated = prepare_original("Build an online store. Use Stripe for payment processing.")
    extraction = extracted(updated, "Use Stripe for payment processing.", Category.CONSTRAINTS_INTEGRATIONS)
    confirmed = decisions(analyse_missing_decisions([extraction], [updated]))[missing.id]
    assert missing.status == RequirementStatus.MISSING
    assert confirmed.status == RequirementStatus.CONFIRMED


@pytest.mark.parametrize("basis", ["inferred", "explicit"])
def test_unrelated_quote_does_not_cover_payment_provider(basis):
    source = prepare_original("Build an online store.")
    item = extracted(source, source.text, Category.CONSTRAINTS_INTEGRATIONS,
                     statement="Use Stripe.", basis=basis)
    result = analyse_missing_decisions([item], [source])
    assert decisions(result)["decision:payment_provider"].status == RequirementStatus.MISSING
    assert not any(req.requirement == "Use Stripe." for req in result.requirements)

def test_unsupported_extracted_amount_keeps_only_grounded_decision_topic():
    source = prepare_original("The budget is USD 5,000.")
    candidate = extracted(source, source.text, Category.BUDGET, statement="The budget is USD 9,000.")
    budget = decisions(analyse_missing_decisions([candidate], [source]))["decision:budget"]
    assert budget.status == RequirementStatus.UNCLEAR
    assert budget.requirement == "Project budget"
    assert budget.evidence[0].quote == source.text
