import json

import pytest

from app.config.categories import Category
from app.engine.clarification_question_generator import generate_clarification_questions
from app.engine.input_processor import prepare_original
from app.engine.missing_decision_analyser import analyse_missing_decisions
from app.engine.requirement_extractor import parse_candidates
from app.services.indexed_extraction import CATEGORIES, IndexedInput


@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize(("statement", "category", "slot", "project_fact"), [
    ("Staff must export reports with responsible team and record owner.", "functional_features", "responsibility_owner", None),
    ("The database must store a project owner field.", "responsibilities_content", "responsibility_owner", None),
    ("Database field named project owner.", "responsibilities_content", "responsibility_owner", None),
    ("The report must include a customer budget field.", "budget", "budget", None),
    ("Store each employee's joining date and delivery deadline.", "timeline", "delivery_deadline", None),
    ("Users must record invoice payment deadlines.", "timeline", "delivery_deadline", None),
    ("The overdue library fine is ₹5 per day.", "budget", "budget", "The development budget is INR 15000."),
    ("Apply a cancellation fee of USD 20 per booking.", "budget", "budget", "The development budget is USD 8000."),
    ("Show book due dates to readers.", "timeline", "delivery_deadline", "Deliver by 2027-08-20."),
    ("Invoices are due on 10 August 2027.", "timeline", "delivery_deadline", "Deliver by 2027-08-20."),
    ("The system must validate the transaction amount and product price.", "budget", "budget", "The development budget is USD 8000."),
    ("Export the payment provider field alongside the amount.", "constraints_integrations", "payment_provider", "Payment gateway: Stripe."),
    ("Store the payment provider field with each order record.", "constraints_integrations", "payment_provider", None),
    ("Administrators must approve customer records.", "functional_features", "responsibility_owner", None),
    ("Display employee names and record owners.", "responsibilities_content", "responsibility_owner", "The client is responsible for final approval."),
    ("Store delivery status and deadline for each parcel.", "timeline", "delivery_deadline", "Deliver by 2027-08-20."),
    ("The invoice report must show the project name and total budget.", "objective_scope", "project_objective", None),
])
def test_project_slots_do_not_inherit_application_fields(indexed, statement, category, slot, project_fact):
    slot_categories = {"budget": "budget", "payment_provider": "constraints_integrations",
                       "responsibility_owner": "responsibilities_content", "delivery_deadline": "timeline"}
    authored = [("An online store website.", "deliverables"), (statement, category)]
    if project_fact:
        authored.append((project_fact, slot_categories[slot]))
    lines = [line for line, _ in authored]
    if indexed:
        lines += [f"Background reference record number {n}." for n in range(25)]
    text = "\n".join(lines)
    source = prepare_original(text)
    if indexed:
        prepared = IndexedInput.prepare(json.dumps({"sources": [source.model_dump(mode="json")]}))
        raw = prepared.expand(json.dumps({"facts": [
            {"c": CATEGORIES.index(Category(model_category)), "r": [number]}
            for number, (_, model_category) in enumerate(authored, 1)
        ], "open": [], "conflicts": [], "context": list(range(len(authored) + 1, len(lines) + 1))}))
    else:
        raw = json.dumps({"candidates": [{"statement": line, "category": model_category, "basis": "explicit",
                                                   "ambiguity": None, "potential_conflict": None,
                                                   "evidence": [{"source_id": source.source_id, "quote": line}]}
                                                  for line, model_category in authored]})
    parsed = parse_candidates(raw, {source.source_id: text}, sources=[source])
    analysis = analyse_missing_decisions(parsed.candidates, [source])
    targets = [row for row in analysis.requirements if row.id == f"decision:{slot}"]
    applications = [row for row in analysis.requirements if row.category == Category.FUNCTIONAL_FEATURES
                    and any(e.quote == statement for e in row.evidence)]
    assert len(applications) == 1 and applications[0].status == "confirmed"
    if project_fact:
        target, = targets
        assert target.status == "confirmed" and {e.quote for e in target.evidence} == {project_fact}
    elif slot == "budget":
        assert not targets
    else:
        target, = targets
        assert target.status == "missing" and not target.evidence
        questions = generate_clarification_questions(analysis.requirements, sources=[source])
        assert any(question.requirement_id == target.id for question in questions)
    assert all(text[e.start:e.end] == e.quote for row in analysis.requirements for e in row.evidence)


def test_a_project_fact_does_not_retain_a_second_citation_about_application_values():
    export = "Staff must export orders with a reported customer budget of USD 100 per record."
    budget = "The development budget is USD 9000."
    source = prepare_original(f"{budget}\n{export}")
    candidates = [{"statement": budget, "category": "budget", "basis": "explicit", "ambiguity": None,
                   "potential_conflict": None, "evidence": [{"source_id": source.source_id, "quote": quote}
                                                            for quote in (budget, export)]}]
    parsed = parse_candidates(json.dumps({"candidates": candidates}), {source.source_id: source.text}, sources=[source])
    result = analyse_missing_decisions(parsed.candidates, [source])
    item, = [row for row in result.requirements if row.id == "decision:budget"]
    assert item.status == "confirmed"
    assert [span.quote for span in item.evidence] == [budget]
