from app.config.categories import Category, ProjectContext
from app.engine.brief_generator import generate_deliverables_checklist, generate_project_brief
from app.engine.clarification_question_generator import generate_clarification_questions
from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.engine.readiness_calculator import calculate_readiness
from app.schemas.analysis import RequirementStatus
from app.schemas.extraction import RequirementCandidate


def candidate(source, text, category, *, quote=None):
    return RequirementCandidate.model_validate({
        "category": category, "statement": text, "basis": "explicit",
        "evidence": [{"source_id": source.source_id, "quote": quote or text}],
        "ambiguity": None, "potential_conflict": None,
    })


def test_brief_separates_confirmed_unknown_and_blockers():
    text = "Build an online store. Accept online payments. Make it modern. Deliver ASAP."
    source = prepare_original(text)
    decisions = analyse_missing_decisions([
        candidate(source, "Build an online store.", Category.DELIVERABLES),
        candidate(source, "Accept online payments.", Category.FUNCTIONAL_FEATURES),
        candidate(source, "Make it modern.", Category.DESIGN_UX),
        candidate(source, "Deliver ASAP.", Category.TIMELINE),
        candidate(source, "Use Stripe.", Category.CONSTRAINTS_INTEGRATIONS, quote="Build an online store."),
    ], [source])
    brief = generate_project_brief(
        decisions.requirements, generate_clarification_questions(decisions.requirements), calculate_readiness(decisions)
    )
    for section in ("Project overview", "Objectives and scope", "Confirmed functional requirements",
                    "Design and technical requirements", "Timeline", "Deliverables", "Acceptance criteria",
                    "Unresolved decisions", "Critical blockers"):
        assert f"## {section}\n" in brief
    assert "## Budget" not in brief
    assert "Accept online payments. (` decision:payment_functionality `)" in brief
    assert "Use Stripe." not in brief
    assert "**Unclear**: Make it modern." in brief
    assert "**Missing**: Payment provider (` decision:payment_provider `)" in brief
    assert "Which payment provider should the checkout use?" in brief
    assert brief.count("What is the required delivery date?") == 1
    assert "## Clarification questions" not in brief


def test_brief_groups_duplicate_open_decisions_without_losing_references_or_distinct_questions():
    source = prepare_original("Build a website. Deliver ASAP.")
    decisions = analyse_missing_decisions([], [source])
    deadline = next(item for item in decisions.requirements if item.id == "decision:delivery_deadline")
    alias = deadline.model_copy(update={"id": "extracted:timeline:alias", "critical": False})
    separate = deadline.model_copy(update={
        "id": "extracted:timeline:preview", "requirement": "Agree on a date for the preview.",
    })
    questions = generate_clarification_questions(decisions.requirements)
    prompt = next(item for item in questions if item.requirement_id == deadline.id)
    alias_question = prompt.model_copy(update={"id": "alias-question", "requirement_id": alias.id})
    separate_question = prompt.model_copy(update={
        "id": "preview-question", "requirement_id": separate.id, "text": "When should the preview be ready?",
    })
    brief = generate_project_brief(
        [*decisions.requirements, alias, separate],
        [*questions, alias_question, separate_question],
        calculate_readiness(decisions),
    )
    merged = next(line for line in brief.splitlines() if alias.id in line)
    assert deadline.id in merged
    assert prompt.text in merged
    assert brief.count(prompt.text) == 1
    assert separate_question.text in brief


def test_document_revision_and_pending_readiness_are_explicit_without_inventing_title():
    source = prepare_original("Build a bookings website.")
    result = analyse_missing_decisions([candidate(source, source.text, Category.DELIVERABLES)], [source])
    brief = generate_project_brief(result.requirements, [], calculate_readiness(result), revision=3, complete=False)
    assert "**Document revision:** 3" in brief
    assert "**Project readiness:** Pending verification" in brief
    assert "### Executive summary" in brief
    assert "**Project name:**" not in brief


def test_checklist_contains_supported_and_pending_deliverables_with_valid_links():
    source = prepare_original("Build an online store.")
    snapshot = analyse_missing_decisions([
        candidate(source, source.text, Category.DELIVERABLES),
    ], [source])
    checklist = generate_deliverables_checklist((*snapshot.requirements, *reversed(snapshot.requirements)))
    assert [(item.requirement_id, item.text) for item in checklist] == [
        ("decision:deliverables", "Confirmed: Build an online store."),
        ("decision:required_pages", "Pending (missing): Required pages"),
    ]
    assert set(item.requirement_id for item in checklist) <= {item.id for item in snapshot.requirements}


def test_brief_escapes_inline_markup_and_newlines():
    source = prepare_original("Export orders as CSV.")
    decisions = analyse_missing_decisions([
        candidate(source, source.text, Category.FUNCTIONAL_FEATURES),
    ], [source], context=ProjectContext())
    requirements = [
        item.model_copy(update={"requirement": "Export <script>alert(1)</script>\n# Fake section"})
        if item.id == "decision:core_functionality" else item for item in decisions.requirements
    ]
    brief = generate_project_brief(requirements, [], calculate_readiness(decisions))
    assert "<script>" not in brief
    assert "&lt;script&gt;" in brief
    assert "\\# Fake section" in brief
    assert "\n# Fake section" not in brief


def test_regeneration_replaces_previous_status_and_question():
    initial = prepare_original("Build a site. Deliver ASAP.")
    updated = prepare_original("Build a site. Deliver by 2027-01-15.")
    before = analyse_missing_decisions([
        candidate(initial, "Deliver ASAP.", Category.TIMELINE),
    ], [initial])
    after = analyse_missing_decisions([
        candidate(updated, "Deliver by 2027-01-15.", Category.TIMELINE),
    ], [updated])

    def render(snapshot):
        return generate_project_brief(
            snapshot.requirements, generate_clarification_questions(snapshot.requirements),
            calculate_readiness(snapshot),
        )

    assert "What is the required delivery date?" in render(before)
    assert "What is the required delivery date?" not in render(after)
    assert "Deliver by 2027-01-15. (` decision:delivery_deadline `)" in render(after)
    assert next(item for item in after.requirements if item.id == "decision:delivery_deadline").status == RequirementStatus.CONFIRMED
