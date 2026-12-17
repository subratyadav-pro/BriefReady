import pytest

from app.config.categories import Category, ProjectContext
from app.engine.input_processor import prepare_clarification, prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.engine.readiness_calculator import calculate_readiness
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


@pytest.mark.parametrize(("directive", "status"), [
    ("Use PostgreSQL.", RequirementStatus.CONFIRMED),
    ("Use SQLite for the database.", RequirementStatus.CONFIRMED),
    ("Use PostgreSQL. Use MySQL.", RequirementStatus.UNCLEAR),
    ("Maybe use PostgreSQL.", None),
    ("Use PostgreSQL if the hosting team approves.", None),
    ("The form has a PostgreSQL checkbox.", None),
])
def test_recovers_omitted_direct_database_choices_conservatively(directive, status):
    source = prepare_original(f"Build a website for a seed library. {directive}")
    result = analyse_missing_decisions([
        extracted(source, "Build a website for a seed library.", Category.DELIVERABLES),
    ], [source])
    technical = [item for item in result.requirements if item.category == Category.CONSTRAINTS_INTEGRATIONS]
    if status is None:
        assert all(item.status != RequirementStatus.CONFIRMED for item in technical)
    else:
        item, = technical
        assert item.status == status
        assert all(source.text[span.start:span.end] == span.quote for span in item.evidence)
        assert " ".join(span.quote for span in item.evidence) == directive
        row = next(row for row in calculate_readiness(result).categories
                   if row.category == Category.CONSTRAINTS_INTEGRATIONS)
        assert row.applicable and row.resolved == (status == RequirementStatus.CONFIRMED)


def test_keeps_both_conflicting_database_choices_when_model_omits_one():
    first, second = "Use PostgreSQL.", "Use MySQL."
    source = prepare_original(f"Build a seed library website. {first} {second}")
    result = analyse_missing_decisions([extracted(source, first, Category.CONSTRAINTS_INTEGRATIONS)], [source])
    item, = [item for item in result.requirements if item.category == Category.CONSTRAINTS_INTEGRATIONS]
    assert item.status == RequirementStatus.UNCLEAR
    assert [span.quote for span in item.evidence] == [first, second]


def test_explicit_database_exclusion_does_not_select_a_database():
    source = prepare_original("Build a seed library website. Do not use PostgreSQL.")
    result = analyse_missing_decisions([], [source])
    technical = [row for row in result.requirements if row.category == Category.CONSTRAINTS_INTEGRATIONS]
    exclusion = next(row for row in technical if row.status == RequirementStatus.CONFIRMED)
    assert exclusion.requirement == "Do not use PostgreSQL."
    assert exclusion.scope_priority.value == "out_of_scope"
    assert next(row for row in technical if row.id == "decision:constraints_or_integrations").status == RequirementStatus.MISSING
    category = next(row for row in calculate_readiness(result).categories if row.category == Category.CONSTRAINTS_INTEGRATIONS)
    assert not category.resolved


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


def test_replays_paraphrased_bookshop_requirements_using_only_exact_source_wording():
    clauses = (
        "Build an e-commerce website for a neighborhood bookshop.",
        "Customers must search the catalog and filter books by genre.",
        "Accept online payments.",
        "Make the storefront look modern.",
        "Deliver by 2027-04-30.",
        "The client will provide product photos.",
    )
    source = prepare_original(" ".join(clauses))
    pairs = (
        (Category.DELIVERABLES, "Create an online bookstore with a loyalty scheme."),
        (Category.FUNCTIONAL_FEATURES, "Allow customers to search and filter the product catalog."),
        (Category.FUNCTIONAL_FEATURES, "Support online payments."),
        (Category.DESIGN_UX, clauses[3]),
        (Category.TIMELINE, "Delivery deadline is April 30, 2027."),
    )
    result = analyse_missing_decisions([
        extracted(source, quote, category, statement=statement)
        for quote, (category, statement) in zip(clauses, pairs)
    ], [source])
    by_id = decisions(result)
    keys = ("deliverables", "core_functionality", "payment_functionality", "design_expectations",
            "delivery_deadline", "content_owner")
    for key, quote in zip(keys, clauses):
        item = by_id[f"decision:{key}"]
        expected = RequirementStatus.UNCLEAR if key == "design_expectations" else RequirementStatus.CONFIRMED
        assert item.status == expected
        assert item.requirement == quote
        assert quote in {span.quote for span in item.evidence}
        assert all(source.text[span.start:span.end] == span.quote for span in item.evidence)
    assert "loyalty scheme" not in " ".join(item.requirement for item in by_id.values())
    assert by_id["decision:payment_provider"].status == RequirementStatus.MISSING
    assert by_id["decision:required_pages"].status == RequirementStatus.MISSING


def test_payment_capability_stays_confirmed_when_the_provider_is_undecided_in_the_same_sentence():
    source = prepare_original("Accept online payments, but the payment provider is TBD.")
    result = analyse_missing_decisions([
        extracted(source, "Accept online payments", Category.FUNCTIONAL_FEATURES),
    ], [source])
    by_id = decisions(result)
    assert by_id["decision:payment_functionality"].status == RequirementStatus.CONFIRMED
    assert by_id["decision:payment_provider"].status == RequirementStatus.UNCLEAR
    assert result.blocker_ids == tuple(item.id for item in result.requirements if item.critical and item.status != "confirmed")
    assert "decision:payment_provider" in result.blocker_ids


@pytest.mark.parametrize("phrase", ["I will supply all product photos.", "Product photos will be supplied by the client."])
def test_explicit_content_owner_is_recovered_even_without_a_candidate(phrase):
    source = prepare_original(f"Build a portfolio website. No online payments are needed. {phrase}")
    by_id = decisions(analyse_missing_decisions([], [source]))
    owner = by_id["decision:content_owner"]
    assert owner.requirement == phrase
    assert owner.status == RequirementStatus.CONFIRMED
    assert "decision:payment_provider" not in by_id


@pytest.mark.parametrize("text", ["The client might provide product photos.",
                                  "The client will provide product photos if we decide to use them.",
                                  "Who will provide the product photos?"])
def test_mentions_of_content_do_not_create_a_commitment(text):
    source = prepare_original(text)
    owner = decisions(analyse_missing_decisions([], [source]))["decision:content_owner"]
    assert owner.status == RequirementStatus.UNCLEAR


def test_deterministic_payment_candidate_does_not_override_an_opposite_statement():
    source = prepare_original("Accept online payments. Do not accept online payments.")
    payment = decisions(analyse_missing_decisions([], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR
    assert "opposite requirement" in payment.reason


def test_a_model_conflict_is_retained_when_a_candidate_paraphrases_the_quote():
    source = prepare_original("Accept online payments. Do not accept online payments.")
    candidate = extracted(source, "Accept online payments.", Category.FUNCTIONAL_FEATURES,
                          statement="Use a web checkout.", potential_conflict="Payment statements conflict.")
    payment = decisions(analyse_missing_decisions([candidate], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR
    assert "unresolved contradiction" in payment.reason


@pytest.mark.parametrize(("quote", "statement", "hint"), [
    ("Accept online payments.", "Support online payments.", "The payment provider is not specified."),
    ("The site must process card payments.", "Support card payments.", "The request does not specify a payment gateway."),
    ("Customers must be able to pay online.", "Customers must be able to pay online.",
     "It is unclear which payment processor should be used."),
    ("Online payments are required.", "Online payments are required.", "The specific payment processor is not named."),
])
def test_provider_only_model_ambiguity_keeps_grounded_payment_capability(quote, statement, hint):
    source = prepare_original(f"Build an online store. {quote}")
    candidate = extracted(source, quote, Category.FUNCTIONAL_FEATURES, statement=statement, ambiguity=hint)
    by_id = decisions(analyse_missing_decisions([candidate], [source]))
    payment = by_id["decision:payment_functionality"]
    assert payment.status == RequirementStatus.CONFIRMED
    assert payment.requirement == quote
    assert [span.quote for span in payment.evidence] == [quote]
    assert all(source.text[span.start:span.end] == span.quote for span in payment.evidence)
    assert by_id["decision:payment_provider"].status == RequirementStatus.MISSING
    assert not by_id["decision:payment_provider"].evidence


@pytest.mark.parametrize(("quote", "hint"), [
    ("Accept online payments.", "The payment provider is not specified and payment may be optional."),
    ("We might support online payments.", "The payment provider is not specified."),
    ("Accept online payments if approved by the owner.", None),
    ("Accept online payments if approved by the owner.", "The payment provider is not specified."),
])
def test_uncertainty_about_payment_capability_remains_unresolved(quote, hint):
    source = prepare_original(f"Build an online store. {quote}")
    candidate = extracted(source, quote, Category.FUNCTIONAL_FEATURES, ambiguity=hint)
    payment = decisions(analyse_missing_decisions([candidate], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR


@pytest.mark.parametrize(("positive", "negative"), [
    ("Accept online payments.", "Online payments must not be processed."),
    ("Customers must be able to pay online.", "Do not accept any online payments."),
    ("Online payments are required.", "No online payments allowed."),
    ("The store must accept card payments.", "Customers must not pay by card."),
])
def test_conflicting_payment_wording_returns_both_verbatim_passages(positive, negative):
    source = prepare_original(f"Build an online store. {positive} {negative}")
    candidate = extracted(source, positive, Category.FUNCTIONAL_FEATURES, ambiguity="The payment provider is unspecified.")
    payment = decisions(analyse_missing_decisions([candidate], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR
    assert "opposite requirement" in payment.reason
    assert {span.quote for span in payment.evidence} == {positive, negative}
    assert all(source.text[span.start:span.end] == span.quote for span in payment.evidence)


def test_different_payment_methods_do_not_conflict():
    source = prepare_original("Accept card payments. Online payments must not be processed.")
    item = extracted(source, "Accept card payments.", Category.FUNCTIONAL_FEATURES)
    payment = decisions(analyse_missing_decisions([item], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.CONFIRMED


@pytest.mark.parametrize(("capability", "implementation", "category", "key"), [
    ("Require users to sign in", "the authentication method is TBD", Category.FUNCTIONAL_FEATURES, "core_functionality"),
    ("Send outage notifications", "the notification service remains undecided", Category.FUNCTIONAL_FEATURES, "core_functionality"),
    ("Create a mobile app for dispatchers", "the mobile platform is not yet decided", Category.DELIVERABLES, "deliverables"),
    ("Save compliance records", "the database engine is pending", Category.FUNCTIONAL_FEATURES, "core_functionality"),
    ("Generate audit reports", "the report format is to be confirmed", Category.FUNCTIONAL_FEATURES, "core_functionality"),
])
def test_independent_implementation_choice_keeps_exact_capability(capability, implementation, category, key):
    source = prepare_original(f"{capability}, but {implementation}.")
    feature = extracted(source, capability, category, ambiguity="A separate choice is still open.",
                        ambiguity_scope="implementation", evidence=[
                            {"source_id": source.source_id, "quote": capability},
                            {"source_id": source.source_id, "quote": implementation},
                        ])
    # A model can mistake an explicit technical choice for a functional feature.
    choice = extracted(source, implementation, Category.FUNCTIONAL_FEATURES)
    result = analyse_missing_decisions([feature, choice], [source])
    by_id = decisions(result)
    stated = by_id[f"decision:{key}"]
    pending = by_id["decision:constraints_or_integrations"]
    assert stated.status == RequirementStatus.CONFIRMED
    assert pending.status == RequirementStatus.UNCLEAR
    assert pending.id in result.blocker_ids
    assert [span.quote for span in stated.evidence] == [capability]
    assert implementation in {span.quote for span in pending.evidence}
    assert all(source.text[span.start:span.end] == span.quote
               for item in (stated, pending) for span in item.evidence)


@pytest.mark.parametrize("text", [
    "Notify members if the owner approves.",
    "Maybe notify members of changes.",
    "Send outage notifications, but the notification service is pending approval before we can notify.",
])
def test_source_qualification_survives_an_implementation_scope(text):
    source = prepare_original(text)
    item = extracted(source, text, Category.FUNCTIONAL_FEATURES, ambiguity_scope="implementation")
    requirement = decisions(analyse_missing_decisions([item], [source]))["decision:core_functionality"]
    assert requirement.status == RequirementStatus.UNCLEAR
    assert requirement.evidence[0].quote == text


def test_explicit_decision_scope_survives_even_without_free_text():
    source = prepare_original("Users must sign in.")
    item = extracted(source, source.text, Category.FUNCTIONAL_FEATURES, ambiguity_scope="decision")
    requirement = decisions(analyse_missing_decisions([item], [source]))["decision:core_functionality"]
    assert requirement.status == RequirementStatus.UNCLEAR


def test_structured_scope_cannot_create_an_unmentioned_implementation_requirement():
    source = prepare_original("Send outage notifications.")
    feature = extracted(source, source.text, Category.FUNCTIONAL_FEATURES,
                        ambiguity_scope="implementation", ambiguity="Vendor selection.")
    unsupported = extracted(source, source.text, Category.CONSTRAINTS_INTEGRATIONS, statement="Use a specific vendor.")
    by_id = decisions(analyse_missing_decisions([feature, unsupported], [source]))
    assert by_id["decision:core_functionality"].status == RequirementStatus.CONFIRMED
    assert "decision:constraints_or_integrations" not in by_id
    assert all("Use a specific vendor" not in item.requirement for item in by_id.values())


@pytest.mark.parametrize("scope", [None, "decision", "implementation"])
def test_an_independent_capability_is_grounded_even_when_warning_scope_is_wrong(scope):
    source = prepare_original("Users must sign in. The authentication method is undecided.")
    capability = extracted(source, "Users must sign in.", Category.FUNCTIONAL_FEATURES,
                           ambiguity="The authentication mechanism has not been agreed.", ambiguity_scope=scope)
    result = analyse_missing_decisions([capability], [source])
    by_id = decisions(result)
    assert by_id["decision:core_functionality"].status == RequirementStatus.CONFIRMED
    assert by_id["decision:constraints_or_integrations"].status == RequirementStatus.UNCLEAR
    assert "decision:constraints_or_integrations" in result.blocker_ids


def test_mislabeled_implementation_warning_cannot_remove_capability_uncertainty():
    source = prepare_original("Build an online store. Accept online payments.")
    capability = extracted(source, "Accept online payments.", Category.FUNCTIONAL_FEATURES,
                           ambiguity="The gateway is unknown and the store might not accept payments.",
                           ambiguity_scope="implementation")
    payment = decisions(analyse_missing_decisions([capability], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR


def test_checkout_context_does_not_steal_authentication_or_its_condition():
    text = "Users must sign in unless guest checkout is approved, and the store must accept card payments."
    source = prepare_original(text)
    item = extracted(source, text, Category.FUNCTIONAL_FEATURES)
    by_id = decisions(analyse_missing_decisions([item], [source]))
    core, payment = (by_id[f"decision:{key}"] for key in ("core_functionality", "payment_functionality"))
    assert core.status == RequirementStatus.UNCLEAR
    assert "condition" in core.reason
    assert [span.quote for span in core.evidence] == ["Users must sign in unless guest checkout is approved"]
    assert payment.status == RequirementStatus.CONFIRMED
    assert [span.quote for span in payment.evidence] == ["the store must accept card payments."]
    assert all(text[span.start:span.end] == span.quote for item in (core, payment) for span in item.evidence)


def test_shared_leading_condition_is_not_dropped_by_action_routing():
    text = "If the pilot is approved, users must sign in, and the store must accept card payments."
    source = prepare_original(text)
    item = extracted(source, "the store must accept card payments.", Category.FUNCTIONAL_FEATURES)
    payment = decisions(analyse_missing_decisions([item], [source]))["decision:payment_functionality"]
    assert payment.status == RequirementStatus.UNCLEAR
    assert "condition" in payment.reason


def test_main_action_repairs_a_wrong_model_category_without_erasing_a_condition():
    text = "Require team leads to sign in if remote approvals are enabled."
    source = prepare_original(text)
    item = extracted(source, text, Category.DESIGN_UX)
    core = decisions(analyse_missing_decisions([item], [source]))["decision:core_functionality"]
    assert core.status == RequirementStatus.UNCLEAR
    assert [span.quote for span in core.evidence] == [text]


def test_only_distinct_integration_needs_make_the_generic_slot_applicable():
    source = prepare_original("Build an online store. Choose a supported payment provider.")
    assert "decision:constraints_or_integrations" not in decisions(analyse_missing_decisions([], [source]))
    restricted = prepare_original("Build an online store. The payment provider must meet EU data residency.")
    generic = decisions(analyse_missing_decisions([], [restricted]))["decision:constraints_or_integrations"]
    assert generic.status == RequirementStatus.UNCLEAR
    assert [span.quote for span in generic.evidence] == ["The payment provider must meet EU data residency."]


def test_same_category_features_keep_stable_ids_and_separate_statuses():
    auth = "Staff must sign in unless the owner approves guest access."
    export = "Export audit reports."
    source = prepare_original(f"{auth} {export}")
    candidates = [extracted(source, text, Category.FUNCTIONAL_FEATURES) for text in (auth, export)]
    first = analyse_missing_decisions(candidates, [source])
    reordered = analyse_missing_decisions(candidates[::-1], [source])
    assert first.requirements == reordered.requirements
    core = [item for item in first.requirements if item.category == Category.FUNCTIONAL_FEATURES]
    assert [(item.requirement, item.status) for item in core] == [(auth, "unclear"), (export, "confirmed")]
    assert len({item.id for item in core}) == 2


@pytest.mark.parametrize(("request_text", "statuses"), [
    ("Users must upload invoices, and the app must send approval notifications.", ["confirmed", "confirmed"]),
    ("Users must sign in unless guest access is approved, and the app must export audit reports.", ["unclear", "confirmed"]),
    ("If the trial is approved, users must sign in, and the app must export audit reports.", ["unclear", "unclear"]),
    ("Users must sign in, and the app must export audit reports, both if approved.", ["unclear", "unclear"]),
])
def test_combined_extraction_keeps_local_and_shared_conditions_with_the_affected_actions(request_text, statuses):
    source = prepare_original(request_text)
    combined = extracted(source, request_text, Category.FUNCTIONAL_FEATURES)
    result = analyse_missing_decisions([combined], [source])
    core = [item for item in result.requirements if item.category == Category.FUNCTIONAL_FEATURES]
    assert [item.status for item in core] == statuses
    assert all(source.text[span.start:span.end] == span.quote for item in core for span in item.evidence)
    if request_text.startswith("If"):
        assert all(any("If the trial is approved" in span.quote for span in item.evidence) for item in core)
    if "both if approved" in request_text:
        assert all(any("both if approved" in span.quote for span in item.evidence) for item in core)


def test_contradiction_quotes_both_sides_without_downgrading_an_independent_feature():
    required, prohibited, independent = "Users must sign in.", "Users must not sign in.", "Export audit reports."
    source = prepare_original(f"{required} {prohibited} {independent}")
    result = analyse_missing_decisions([
        extracted(source, required, Category.FUNCTIONAL_FEATURES),
        extracted(source, independent, Category.FUNCTIONAL_FEATURES),
    ], [source])
    core = [item for item in result.requirements if item.category == Category.FUNCTIONAL_FEATURES]
    assert [item.status for item in core] == ["unclear", "confirmed"]
    assert {span.quote for span in core[0].evidence} == {required, prohibited}
    from app.engine.clarification_question_generator import generate_clarification_questions
    question = next(q for q in generate_clarification_questions(result.requirements) if q.requirement_id == core[0].id)
    assert required in question.text and prohibited in question.text
    assert "Which should we follow?" in question.text


def test_conflict_question_selects_the_opposing_pair_when_there_are_extra_citations():
    positive, negative, context = (
        "Editors must archive approved reports.", "Editors must not archive approved reports.",
        "The regional office opens at nine.",
    )
    source = prepare_original(f"{positive} {negative} {context}")
    item = extracted(source, positive, Category.FUNCTIONAL_FEATURES, potential_conflict="The archive instructions differ.",
                     evidence=[{"source_id": source.source_id, "quote": line} for line in (context, positive, negative)])
    result = analyse_missing_decisions([item], [source])
    conflict = decisions(result)["decision:core_functionality"]
    from app.engine.clarification_question_generator import generate_clarification_questions
    question = next(q for q in generate_clarification_questions(result.requirements) if q.requirement_id == conflict.id)
    assert positive in question.text and negative in question.text
    assert context not in question.text


def test_relabelled_deliverable_does_not_absorb_a_real_feature():
    text = "Build a project dashboard. Users must export reports from the dashboard."
    source = prepare_original(text)
    artifact = extracted(source, "Build a project dashboard.", Category.FUNCTIONAL_FEATURES,
                         statement="Create a project dashboard.")
    feature = extracted(source, "Users must export reports from the dashboard.", Category.FUNCTIONAL_FEATURES)
    result = analyse_missing_decisions([artifact, feature], [source])
    confirmed = {(row.category, row.requirement) for row in result.requirements if row.status == "confirmed"}
    assert confirmed == {
        (Category.DELIVERABLES, "Build a project dashboard."),
        (Category.FUNCTIONAL_FEATURES, feature.statement),
    }
def test_quality_targets_and_dependencies_are_separate_from_features_and_deadlines():
    facts = [
        "The dashboard must load within 2 seconds.",
        "If the board agrees, launch depends on approval from the library board.",
        "Export incident reports.",
    ]
    source = prepare_original(" ".join(facts))
    candidates = [extracted(source, fact, category) for fact, category in
                  zip(facts, ("functional_features", "timeline", "functional_features"), strict=True)]

    def details(result):
        return {item.requirement: item for item in result.requirements if item.requirement in facts}

    first = analyse_missing_decisions(candidates, [source])
    indexed = details(first)
    assert len(indexed) == 3
    assert indexed[facts[0]].facet == "quality" and indexed[facts[0]].status == "confirmed"
    assert indexed[facts[1]].facet == "dependency" and indexed[facts[1]].status == "unclear"
    assert indexed[facts[2]].category == "functional_features" and indexed[facts[2]].status == "confirmed"
    assert indexed == details(analyse_missing_decisions(list(reversed(candidates)), [source]))
    assert indexed[facts[0]].id == details(analyse_missing_decisions(candidates[:1], [source]))[facts[0]].id
    row = next(row for row in calculate_readiness(first).categories if row.category == "constraints_integrations")
    assert row.applicable and not row.resolved


@pytest.mark.parametrize(("text", "warning", "status"), [
    ("Upload signed permit forms.", "The file type and upload destination are undecided.", "confirmed"),
    ("Archivists must export approved logs.", "The file format and export roles are unspecified.", "confirmed"),
    ("Visitors must upload photos if the trial proceeds.", "The file format is unspecified.", "unclear"),
    ("Upload documents.", "Whether document upload is required is undecided.", "unclear"),
    ("Only administrators must upload audit notes.", "The file format and upload destination are unspecified.", "unclear"),
])
def test_transfer_details_do_not_override_the_capability_scope(text, warning, status):
    source = prepare_original(text)
    item = extracted(source, text, Category.FUNCTIONAL_FEATURES, ambiguity=warning, ambiguity_scope="decision")
    requirements = analyse_missing_decisions([item], [source]).requirements
    match = next(entry for entry in requirements if entry.requirement == text)
    assert match.status == status and match.evidence[0].quote == text


def test_only_a_pure_artifact_is_rerouted_from_project_purpose():
    artifact = "Build a repairs portal."
    purpose = "Build a dashboard to reduce reporting delays."
    source = prepare_original(f"{artifact} {purpose}")
    result = analyse_missing_decisions([
        extracted(source, artifact, Category.OBJECTIVE_SCOPE),
        extracted(source, purpose, Category.OBJECTIVE_SCOPE),
    ], [source])
    matches = [item for item in result.requirements if item.requirement in (artifact, purpose)]
    assert [(item.category, item.requirement) for item in matches] == [
        (Category.OBJECTIVE_SCOPE, purpose), (Category.DELIVERABLES, artifact),
    ]
