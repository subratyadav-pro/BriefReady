import asyncio
import json
import os
import subprocess
import sys

import pytest
from httpx import ASGITransport, AsyncClient, MockTransport, ReadTimeout, Response

from app.api.request_limits import RequestLimits
from app.api.routes import get_provider, get_request_limits, get_settings
from app.config.settings import Settings
from app.main import app
from app.schemas.analysis import Analysis, MAX_BODY_BYTES
from app.services.llm_provider import GeminiProvider, ProviderRateLimited, ProviderTimeout, ProviderUnavailable


class OfflineProvider:
    def __init__(self):
        self.calls = []
        self.response = None
        self.error = None

    async def complete(self, *, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        self.calls.append(sources)
        if self.error:
            raise self.error
        if self.response is not None:
            return self.response
        text = sources[0]["text"]
        return json.dumps({"candidates": [
            {
                "category": category, "statement": quote, "basis": "explicit",
                "evidence": [{"source_id": sources[0]["source_id"], "quote": quote}],
                "ambiguity": None, "potential_conflict": None,
            }
            for category, quote in (
                ("deliverables", "Build a portfolio website."),
                ("deliverables", "Include Home and Contact pages."),
                ("timeline", "Deliver ASAP."),
                ("functional_features", "Must have: Export incident reports."),
            ) if quote in text
        ]})


@pytest.fixture(autouse=True)
def offline_provider(monkeypatch):
    provider = OfflineProvider()
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    limits = RequestLimits()
    monkeypatch.setitem(app.dependency_overrides, get_request_limits, lambda: limits)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(
        _env_file=None, llm_provider="gemini", gemini_api_key=None, llm_api_key=None,
        llm_max_attempts=2, snapshot_signing_key=None,
    ))
    return provider


async def request_health(origin: str | None = None):
    headers = {"Origin": origin} if origin else {}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        return await client.get("/api/health", headers=headers)


def test_health():
    response = asyncio.run(request_health())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_returns_public_service_info_without_provider():
    response = asyncio.run(request_api("GET", "/"))
    assert response.status_code == 200
    assert response.json() == {
        "service": "BriefReady API",
        "version": "1.0.4",
        "status": "online",
        "website": "https://briefready-flax-phi.vercel.app/",
        "health": "/api/health",
    }


def test_health_allows_vite_origin():
    origin = "http://127.0.0.1:5173"
    response = asyncio.run(request_health(origin))
    assert response.headers["access-control-allow-origin"] == origin


def test_health_does_not_allow_unlisted_origin():
    response = asyncio.run(request_health("https://unlisted.example"))
    assert "access-control-allow-origin" not in response.headers

async def request_api(method, path, **kwargs):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        return await client.request(method, path, **kwargs)


def snapshot(response):
    assert response.status_code == 200
    result = Analysis.model_validate_json(response.content)
    assert result.snapshot_token
    return result


def analyze(text):
    return snapshot(asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text})))


def refine(previous, **changes):
    return asyncio.run(request_api("POST", "/api/refine", json={
        "previous": previous.model_dump(mode="json"), **changes,
    }))


def test_schema_errors_do_not_echo_request_text():
    private_text = "PRIVATE CLIENT REQUEST"
    response = asyncio.run(request_api("POST", "/api/analyze", json={
        "request_text": f"{private_text} " * 1_000,
    }))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert private_text not in response.text


def test_refine_rejects_empty_changes(analysis_payload):
    response = asyncio.run(request_api("POST", "/api/refine", json={"previous": analysis_payload}))
    assert response.status_code == 422
    assert set(response.json()) == {"error"}


def test_body_limit_handles_streamed_json():
    async def body():
        yield b'{"request_text":"'
        yield b"x" * (128 * 1024)
        yield b'"}'

    response = asyncio.run(request_api(
        "POST", "/api/analyze", content=body(), headers={"Content-Type": "application/json"},
    ))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "body_too_large"


def test_analyze_allows_json_cors_preflight():
    origin = "http://127.0.0.1:5173"
    response = asyncio.run(request_api("OPTIONS", "/api/analyze", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    }))
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_openapi_documents_success_and_error_contracts():
    response = asyncio.run(request_api("GET", "/openapi.json"))
    paths = response.json()["paths"]
    for path, schema in (("/api/analyze", "AnalyzeRequest"), ("/api/refine", "RefineRequest")):
        operation = paths[path]["post"]
        request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
        assert request_schema["$ref"].endswith(f"/{schema}")
        responses = operation["responses"]
        assert responses["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/Analysis")
        assert "501" not in responses
        for status in ("400", "413", "422", "429", "500", "502", "504"):
            assert responses[status]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")


def test_body_limit_accepts_exactly_128_kib():
    body = b'{"request_text":"Build a portfolio website."}'
    response = asyncio.run(request_api(
        "POST", "/api/analyze", content=body.ljust(128 * 1024),
        headers={"Content-Type": "application/json"},
    ))
    assert response.status_code == 200


@pytest.mark.parametrize("basis", [None, "inferred", "explicit"])
def test_no_usable_extraction_never_produces_a_signed_assessment(monkeypatch, offline_provider, basis):
    text = "Weather around the harbor is usually mild."

    async def complete(*, source_data, **kwargs):
        source, = json.loads(source_data)["sources"]
        return json.dumps({"candidates": [] if basis is None else [{
            "category": "functional_features", "statement": "Users must download forecasts.", "basis": basis,
            "ambiguity": None, "potential_conflict": None,
            "evidence": [{"source_id": source["source_id"], "quote": text}],
        }]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text}))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "analysis_unusable"
    assert response.headers["X-Request-ID"]
    assert response.headers["X-Analysis-Quality"] == "failed"
    assert "readiness" not in response.json()
    assert text not in response.text


def test_grounded_vague_request_has_a_valid_zero_score(monkeypatch, offline_provider):
    text = "Deliver ASAP."

    async def complete(*, source_data, **kwargs):
        source, = json.loads(source_data)["sources"]
        return json.dumps({"candidates": [{
            "category": "timeline", "statement": text, "basis": "explicit", "ambiguity": "No date supplied.",
            "potential_conflict": None, "evidence": [{"source_id": source["source_id"], "quote": text}],
        }]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze(text)
    assert result.readiness.score == 0
    assert len(result.warnings) == 1
    assert any(item.status == "unclear" and item.evidence[0].quote == text for item in result.requirements)


def test_empty_extraction_can_only_return_evidence_backed_partial_analysis(monkeypatch, offline_provider):
    async def complete(**kwargs):
        return '{"candidates":[]}'

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze("Build a portfolio website. Deliver by 2027-03-30.")
    assert any(item.status == "confirmed" and item.evidence for item in result.requirements)
    assert any("only part" in warning for warning in result.warnings)
    assert all(item.evidence for item in result.requirements)


@pytest.mark.parametrize("finish", ["STOP", "MAX_TOKENS"])
def test_long_gemini_input_uses_one_compact_request_and_never_accepts_truncation(monkeypatch, finish):
    deadline = "Deliver by 2027-05-14."
    text = "Reference: " + "🚲" * (10_000 - len(deadline) - len("Reference: \n")) + "\n" + deadline
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="synthetic-test-key", llm_max_attempts=1)
    calls = []

    def upstream(request):
        wire = json.loads(request.content)
        calls.append(wire)
        source, = json.loads(wire["contents"][0]["parts"][0]["text"])["sources"]
        assert source["text"] == text and len(source["text"]) == 10_000
        spec = wire["generationConfig"]["responseJsonSchema"]["$defs"]["RequirementCandidate"]
        assert "statement" not in spec["properties"] and "statement" not in spec["required"]
        body = {"candidates": [{"category": "timeline", "basis": "explicit", "ambiguity": None,
                                "ambiguity_scope": None, "potential_conflict": None,
                                "evidence": [{"source_id": source["source_id"], "quote": deadline}]}]}
        return Response(200, json={"candidates": [{"finishReason": finish,
                                                  "content": {"parts": [{"text": json.dumps(body)}]}}]})

    provider = GeminiProvider(settings, transport=MockTransport(upstream))
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text}))
    assert len(calls) == 1
    if finish == "MAX_TOKENS":
        assert response.status_code == 502
        assert response.headers["X-Analysis-Quality"] == "failed"
        assert "readiness" not in response.json()
    else:
        result = snapshot(response)
        assert response.headers["X-Analysis-Quality"] == "completed"
        span, = next(row.evidence for row in result.requirements if row.id == "decision:delivery_deadline")
        assert span.start == 10_000 - len(deadline) and text[span.start:span.end] == deadline


def test_malformed_json_has_normalized_error():
    response = asyncio.run(request_api(
        "POST", "/api/analyze", content=b'{"request_text":',
        headers={"Content-Type": "application/json"},
    ))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_analysis_and_refinement_preserve_provenance_and_regenerate_outputs(offline_provider):
    text = "  \U0001f4da\r\nBuild a portfolio website. Include Home and Contact pages. Deliver ASAP.  "
    first = analyze(text)
    assert first.analysis_id != analyze(text).analysis_id
    assert first.revision == 1
    assert first.sources[0].text == text
    deliverables = next(item for item in first.requirements if item.id == "decision:deliverables")
    assert deliverables.evidence[0].start == text.index("Build")
    assert len(text[:deliverables.evidence[0].start].encode("utf-16-le")) // 2 == deliverables.evidence[0].start + 1
    deadline = "decision:delivery_deadline"
    question = next(item for item in first.questions if item.requirement_id == deadline)
    assert deadline in first.readiness.blocker_ids
    second = snapshot(refine(first, answers=[
        {"requirement_id": deadline, "question_id": question.id, "answer": "Deliver by 2027-01-15."},
    ], edits=[{"requirement_id": deliverables.id, "proposed_text": "Include a shopping cart."}]))
    assert second.analysis_id == first.analysis_id and second.revision == 2
    assert second.sources[0] == first.sources[0]
    assert second.sources[-1].text == "Deliver by 2027-01-15."
    assert second.clarifications[0].source_id == second.sources[-1].source_id
    assert second.clarifications[0].question_id == question.id
    assert [item.id for item in second.requirements] == [item.id for item in first.requirements]
    assert deadline not in second.readiness.blocker_ids
    assert not any(item.id == question.id for item in second.questions)
    assert "Deliver by 2027-01-15." in second.brief
    edited = next(item for item in second.requirements if item.id == deliverables.id)
    assert edited.status == "unclear" and edited.origin == "user" and edited.review_status == "edited"
    assert edited.evidence == deliverables.evidence
    assert any(item.text == "Pending (unclear): Include a shopping cart." for item in second.checklist)
    assert len(offline_provider.calls) == 2


def test_conflicting_answers_then_explicit_correction_recalculate_readiness():
    deadline = "decision:delivery_deadline"
    first = analyze("Build a portfolio website. Include Home and Contact pages. Deliver ASAP.")

    def answer(previous, text):
        return snapshot(refine(previous, answers=[{"requirement_id": deadline, "answer": text}]))

    second = answer(first, "Deliver by 2027-01-15.")
    assert second.readiness.resolved_categories == first.readiness.resolved_categories + 1
    third = answer(second, "Deliver by 2027-01-22.")
    assert third.readiness.resolved_categories == first.readiness.resolved_categories
    assert deadline in third.readiness.blocker_ids
    assert any("take precedence" in item.text for item in third.questions if item.requirement_id == deadline)
    fourth = answer(third, "Correction: Deliver by 2027-02-01.")
    assert fourth.readiness.score == second.readiness.score
    assert deadline not in fourth.readiness.blocker_ids
    assert fourth.sources[:-1] == third.sources
    assert fourth.clarifications[:-1] == third.clarifications


def test_edit_only_rebuilds_output_without_provider(offline_provider):
    first = analyze("Build a portfolio website.")
    second = snapshot(refine(first, edits=[
        {"requirement_id": "decision:deliverables", "review_status": "verified"},
    ]))
    assert next(item for item in second.requirements if item.id == "decision:deliverables").review_status == "verified"
    assert second.readiness == first.readiness and second.revision == 2
    assert len(offline_provider.calls) == 1


def test_deterministic_batch_preserves_history_and_outputs_during_provider_outage(offline_provider):
    first = analyze("Build a portfolio website. Deliver ASAP. Budget TBD. Database is undecided.")
    offline_provider.error = ProviderUnavailable("Synthetic outage.")
    replies = {
        "decision:delivery_deadline": "Deliver by 26 February 2027. Keep the current scope unchanged.",
        "decision:budget": "The project budget is INR 25,000.",
        "decision:constraints_or_integrations": "Use PostgreSQL.",
        "decision:responsibility_owner": "The library team will own the project and give final approval.",
    }
    questions = {q.requirement_id: q.id for q in first.questions}
    answers = [{"requirement_id": k, "question_id": questions[k], "answer": v} for k, v in replies.items()]
    second = snapshot(refine(first, answers=answers))
    assert len(offline_provider.calls) == 1
    assert second.analysis_id == first.analysis_id and second.revision == 2
    assert second.sources[0] == first.sources[0]
    assert [entry.answer for entry in second.clarifications] == list(replies.values())
    before = {r.id: r for r in first.requirements}
    after = {r.id: r for r in second.requirements}
    assert after.keys() == before.keys()
    assert all(after[k] == old for k, old in before.items() if k not in replies)
    sources = {source.source_id: source.text for source in second.sources}
    for key in replies:
        assert after[key].status == "confirmed"
        assert all(sources[e.source_id][e.start:e.end] == e.quote for e in after[key].evidence)
        assert after[key].requirement in second.brief
    assert after["decision:delivery_deadline"].evidence[0].quote == "Deliver by 26 February 2027."
    assert second.readiness.resolved_categories > first.readiness.resolved_categories
    assert all(q.requirement_id not in replies for q in second.questions)
    assert second.checklist == first.checklist
    # A second signed refinement verifies the revised signature and duplicate prevention.
    repeated = snapshot(refine(second, answers=[{
        "requirement_id": "decision:budget", "answer": replies["decision:budget"],
    }]))
    assert repeated.revision == 3 and repeated.sources == second.sources
    assert repeated.clarifications == second.clarifications
    assert len(offline_provider.calls) == 1


@pytest.mark.parametrize(("key", "reply"), [
    ("delivery_deadline", "Deliver by 30 February 2027."),
    ("delivery_deadline", "Deliver by 04/05/2027."),
    ("delivery_deadline", "Deliver by 26 February 2027 if the board approves."),
    ("budget", "25,000"),
    ("budget", "INR 25,000 or USD 1,000."),
    ("responsibility_owner", "Someone will own the project."),
    ("constraints_or_integrations", "Use PostgreSQL or SQLite."),
    ("constraints_or_integrations", "Use FastAPI for the backend."),
    ("responsibility_owner", "No."),
])
def test_ambiguous_invalid_or_wrong_scope_answers_reach_existing_ai_pipeline(offline_provider, key, reply):
    first = analyze("Build a portfolio website. Deliver ASAP. Budget TBD. Database is undecided.")
    offline_provider.error = ProviderUnavailable("Synthetic outage.")
    identifier = f"decision:{key}"
    question = next(q for q in first.questions if q.requirement_id == identifier)
    failed = refine(first, answers=[{
        "requirement_id": identifier, "question_id": question.id, "answer": reply,
    }])
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "provider_unavailable"
    assert len(offline_provider.calls) == 2


def test_explicit_backend_framework_is_resolved_without_provider(offline_provider):
    first = analyze("Build a portfolio website. The backend framework is undecided.")
    item = next(r for r in first.requirements if r.id == "decision:constraints_or_integrations")
    question = next(q for q in first.questions if q.requirement_id == item.id)
    second = snapshot(refine(first, answers=[{
        "requirement_id": item.id, "question_id": question.id, "answer": "Use FastAPI for the backend.",
    }]))
    assert next(r for r in second.requirements if r.id == item.id).status == "confirmed"
    assert len(offline_provider.calls) == 1


def test_named_owner_resolves_an_explicitly_open_ownership_question(offline_provider):
    first = analyze("Build a portfolio website. The project owner is still undecided.")
    identifier = "decision:responsibility_owner"
    question = next(q for q in first.questions if q.requirement_id == identifier)
    answer = "The library team is the project owner."
    result = snapshot(refine(first, answers=[{
        "requirement_id": identifier, "question_id": question.id, "answer": answer,
    }]))
    chosen = next(row for row in result.requirements if row.id == identifier)
    assert chosen.requirement == answer and chosen.status == "confirmed"
    assert len(offline_provider.calls) == 1


def test_scoped_confirmation_keeps_original_words_and_new_answer(offline_provider):
    from app.schemas.analysis import RequirementStatus
    from app.engine.clarification_history import ClarificationHistory
    from app.engine.conflict_reconciliation import UNVERIFIED_CONFLICT_WARNING
    from app.engine.missing_decision_analyser import DecisionAnalysis, category_rules, infer_project_context
    from app.services.analysis_service import assemble_analysis
    from app.services.snapshot_integrity import SnapshotSigner

    first = analyze("Build a portfolio website. Must have: Export incident reports.")
    target = next(item for item in first.requirements if "Export incident reports" in item.requirement)
    source = first.sources[0]
    requirements = tuple(
        item.model_copy(update={
            "status": RequirementStatus.UNCLEAR, "reason": UNVERIFIED_CONFLICT_WARNING,
            "requirement": item.evidence[0].quote,
        }) if item.id == target.id else item for item in first.requirements
    )
    prior = SnapshotSigner(app.dependency_overrides[get_settings]()).sign(assemble_analysis(
        ClarificationHistory((source,)),
        DecisionAnalysis(requirements, category_rules(infer_project_context((source,)))),
        analysis_id=first.analysis_id, revision=1,
    ))
    question = next(q for q in prior.questions if q.requirement_id == target.id)
    assert question.text.endswith("Should we follow that instruction or change it?")
    revised = snapshot(refine(prior, answers=[{
        "requirement_id": target.id, "question_id": question.id, "answer": "Yes, follow that instruction.",
    }]))
    result = next(item for item in revised.requirements if item.id == target.id)
    assert result.status == "confirmed"
    assert [(e.source_id, e.quote) for e in result.evidence] == [
        (source.source_id, result.requirement),
        (revised.sources[-1].source_id, "Yes, follow that instruction."),
    ]
    assert len(offline_provider.calls) == 1


def test_analysis_isolates_an_unverifiable_conflict_without_hiding_the_gap(monkeypatch, offline_provider):
    source = "Build a shop dashboard. Registration is required, but guest checkout is needed. Budget around ₹30,000."

    async def complete(*, source_data, **kwargs):
        record = json.loads(source_data)["sources"][0]
        return json.dumps({"candidates": [
            {"category": category, "statement": statement, "basis": "explicit", "ambiguity": None,
             "potential_conflict": conflict, "evidence": [{"source_id": record["source_id"], "quote": quote}]}
            for category, statement, quote, conflict in (
                ("deliverables", "Build a shop dashboard.", "Build a shop dashboard.", None),
                ("functional_features", "Registration is optional.", "Registration is required", "Checkout rules conflict."),
            )
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze(source)
    assert result.sources[0].text == source
    assert any(item.status == "confirmed" and item.requirement == "Build a shop dashboard." for item in result.requirements)
    assert all(item.requirement != "Registration is optional." for item in result.requirements)
    assert any("conflicting details couldn’t be verified" in warning for warning in result.warnings)


@pytest.fixture
def archive_conflict(monkeypatch, offline_provider):
    quotes = ("Staff must archive closed cases.", "Staff must not archive closed cases.", "Upload intake forms.")

    async def complete(*, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        offline_provider.calls.append(sources)
        return json.dumps({"candidates": [{
            "category": "functional_features", "statement": quote, "basis": "explicit",
            "evidence": [{"source_id": sources[0]["source_id"], "quote": quote}],
            "ambiguity": None, "potential_conflict": "Opposing directions." if index < 2 else None,
        } for index, quote in enumerate(quotes)]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze("📁 Case handling\n" + "\n".join(quotes))
    question = next(question for question in result.questions if question.conflict_evidence)
    assert {span.quote for span in question.conflict_evidence} == set(quotes[:2])
    assert all(result.sources[0].text[span.start:span.end] == span.quote for span in question.conflict_evidence)
    return result, question, quotes


@pytest.mark.parametrize("mode", ["source", "custom"])
def test_resolve_an_archive_conflict_without_provider_and_keep_provenance(archive_conflict, offline_provider, mode):
    first, question, quotes = archive_conflict
    revised = snapshot(refine(first, answers=[{
        "requirement_id": question.requirement_id, "question_id": question.id, "answer": quotes[1], "resolution": mode,
    }]))
    chosen = next(item for item in revised.requirements if item.id == question.requirement_id)
    assert chosen.status == "confirmed" and chosen.requirement == quotes[1]
    assert [span.quote for span in chosen.evidence] == [quotes[1], quotes[1]]
    assert next(item for item in revised.requirements if item.requirement == quotes[2]) == next(
        item for item in first.requirements if item.requirement == quotes[2]
    )
    assert revised.analysis_id == first.analysis_id and revised.revision == first.revision + 1
    assert revised.sources[0] == first.sources[0] and revised.clarifications[-1].resolution == mode
    assert all(item.id != question.id for item in revised.questions)
    later = snapshot(refine(revised, answers=[{
        "requirement_id": "decision:delivery_deadline", "answer": "Deliver by 2027-06-01.",
    }]))
    assert next(item for item in later.requirements if item.id == question.requirement_id) == chosen
    assert len(offline_provider.calls) == 1


def test_unrelated_custom_resolution_stays_open_and_is_recorded(archive_conflict, offline_provider):
    first, question, _ = archive_conflict
    revised = snapshot(refine(first, answers=[{
        "requirement_id": question.requirement_id, "question_id": question.id,
        "answer": "Open a cafeteria.", "resolution": "custom",
    }]))
    follow_up = next(item for item in revised.questions if item.id == question.id)
    assert follow_up.follow_up and follow_up.conflict_evidence == question.conflict_evidence
    assert revised.clarifications[-1].answer == "Open a cafeteria."
    assert next(item for item in revised.requirements if item.id == question.requirement_id).status == "unclear"
    assert len(offline_provider.calls) == 1


def test_rejects_invented_option_and_tampered_conflict_options(archive_conflict, offline_provider):
    first, question, quotes = archive_conflict
    answer = {"requirement_id": question.requirement_id, "question_id": question.id,
              "answer": quotes[2], "resolution": "source"}
    assert refine(first, answers=[answer]).status_code == 422
    data = first.model_dump(mode="json")
    next(item for item in data["questions"] if item["id"] == question.id)["conflict_evidence"].reverse()
    answer["answer"] = quotes[1]
    result = asyncio.run(request_api("POST", "/api/refine", json={"previous": data, "answers": [answer]}))
    assert result.status_code == 400 and result.json()["error"]["code"] == "invalid_snapshot"
    assert len(offline_provider.calls) == 1


@pytest.mark.parametrize(("category", "facts", "replacement"), [
    ("timeline", ("Deliver by 2027-06-01.", "Deliver by 2027-06-14."), "Deliver by 2027-06-25."),
    ("budget", ("The budget is USD 5,000.", "The budget is USD 6,000."), "The budget is USD 7,000."),
])
def test_contextual_numeric_conflicts_accept_a_new_direct_value(monkeypatch, offline_provider, category, facts, replacement):
    async def complete(*, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        offline_provider.calls.append(sources)
        return json.dumps({"candidates": [{
            "category": category, "statement": fact, "basis": "explicit",
            "evidence": [{"source_id": sources[0]["source_id"], "quote": fact}],
            "ambiguity": None, "potential_conflict": None,
        } for fact in facts]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    first = analyze("\n".join(facts))
    question = next(question for question in first.questions if question.conflict_evidence)
    assert {span.quote for span in question.conflict_evidence} == set(facts)
    revised = snapshot(refine(first, answers=[{
        "requirement_id": question.requirement_id, "question_id": question.id,
        "answer": replacement, "resolution": "custom",
    }]))
    updated = next(item for item in revised.requirements if item.id == question.requirement_id)
    assert updated.status == "confirmed" and updated.requirement == replacement
    assert updated.evidence[0].quote == replacement and revised.sources[0] == first.sources[0]
    assert len(offline_provider.calls) == 1


def test_scope_priority_is_signed_and_editable_without_reclassifying_or_consuming_quota(offline_provider):
    text = "Must have: Export incident reports."
    first = analyze(text)
    item = next(item for item in first.requirements if item.requirement == text)
    assert item.scope_priority.model_dump(mode="json") == {"value": "must_have", "source": "request"}
    assert first.model_dump(mode="json")["requirements"][0].get("facet") is None

    second = snapshot(refine(first, edits=[{"requirement_id": item.id, "scope_priority": "out_of_scope"}]))
    saved = next(entry for entry in second.requirements if entry.id == item.id)
    assert saved.scope_priority.model_dump(mode="json") == {"value": "out_of_scope", "source": "user"}
    assert saved.model_dump(exclude={"scope_priority"}) == item.model_dump(exclude={"scope_priority"})
    assert second.sources == first.sources and second.readiness == first.readiness
    assert second.analysis_id == first.analysis_id and second.revision == 2

    deadline = next(entry for entry in second.requirements if entry.id == "decision:delivery_deadline")
    third = snapshot(refine(second, answers=[{"requirement_id": deadline.id, "answer": "Deliver by 2027-02-15."}]))
    assert next(entry for entry in third.requirements if entry.id == item.id) == saved
    cleared = snapshot(refine(third, edits=[{"requirement_id": item.id, "scope_priority": None}]))
    assert next(entry for entry in cleared.requirements if entry.id == item.id) == item
    assert len(offline_provider.calls) == 1

    unsigned = second.model_dump(mode="json")
    next(entry for entry in unsigned["requirements"] if entry["id"] == item.id)["scope_priority"]["value"] = "could_have"
    response = asyncio.run(request_api("POST", "/api/refine", json={
        "previous": unsigned, "edits": [{"requirement_id": item.id, "scope_priority": None}],
    }))
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_snapshot"


@pytest.mark.parametrize(("answer", "expected"), [
    ("Use the campus mail relay as the notification delivery service.", "confirmed"),
    ("Use any relay as the notification delivery service.", "unclear"),
    ("Use the campus mail relay as the notification delivery service if approved.", "unclear"),
    ("Use SQLite as the database.", "unclear"),
])
def test_refinement_selects_only_a_definite_linked_implementation_choice(monkeypatch, offline_provider, answer, expected):
    quote = "The notification delivery service is undecided."

    async def complete(*, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        offline_provider.calls.append(sources)
        return json.dumps({"candidates": [{
            "category": "constraints_integrations", "statement": quote, "basis": "explicit",
            "evidence": [{"source_id": source["source_id"], "quote": source["text"]} for source in sources],
            "ambiguity": None, "ambiguity_scope": "implementation", "potential_conflict": None,
        }]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    first = analyze(quote)
    key = "decision:constraints_or_integrations"
    question = next(item for item in first.questions if item.requirement_id == key)
    updated = snapshot(refine(first, answers=[{"requirement_id": key, "question_id": question.id, "answer": answer}]))
    entry = next(item for item in updated.requirements if item.id == key)
    assert entry.status == expected and updated.sources[0] == first.sources[0]
    if expected == "confirmed":
        assert entry.requirement == answer and [span.quote for span in entry.evidence] == [answer]


@pytest.mark.parametrize("priority", ["favorite", {"value": "must_have", "source": "request"}])
def test_client_cannot_assert_request_provenance_in_priority_edit(priority):
    first = analyze("Build a portfolio website.")
    result = refine(first, edits=[{"requirement_id": "decision:deliverables", "scope_priority": priority}])
    assert result.status_code == 422


def test_linked_quality_target_preserves_requirement_id_and_user_priority(monkeypatch, offline_provider):
    original = "If the pilot continues, the dashboard must load within 2 seconds."
    answer = "The dashboard must load within 3 seconds."

    async def quality_provider(*, source_data, **kwargs):
        sources = json.loads(source_data)["sources"]
        offline_provider.calls.append(sources)
        return json.dumps({"candidates": [{
            "category": "constraints_integrations", "statement": source["text"], "basis": "explicit",
            "evidence": [{"source_id": source["source_id"], "quote": source["text"]}],
            "ambiguity": None, "potential_conflict": None,
        } for source in sources]})

    monkeypatch.setattr(offline_provider, "complete", quality_provider)
    first = analyze(original)
    item = next(entry for entry in first.requirements if entry.facet == "quality")
    assert item.status == "unclear"
    second = snapshot(refine(first, edits=[{"requirement_id": item.id, "scope_priority": "should_have"}]))
    third = snapshot(refine(second, answers=[{"requirement_id": item.id, "answer": answer}]))
    [updated] = [entry for entry in third.requirements if entry.facet == "quality"]
    assert updated.id == item.id and updated.requirement == answer and updated.status == "confirmed"
    assert updated.scope_priority.model_dump(mode="json") == {"value": "should_have", "source": "user"}
    assert third.sources[0] == first.sources[0]
    assert updated.evidence[0].quote == answer and third.clarifications[-1].requirement_id == item.id
    assert len(offline_provider.calls) == 2


@pytest.mark.parametrize("target", ["analysis_id", "revision", "brief", "source_text", "unsigned"])
def test_tampered_snapshots_are_rejected_before_provider(target, offline_provider):
    first = analyze("Build a portfolio website.")
    data = first.model_dump(mode="json")
    if target == "source_text":
        data["sources"][0]["text"] += " Altered."
    elif target == "unsigned":
        data.pop("snapshot_token")
    else:
        data[target] = 99 if target == "revision" else "tampered"
    response = asyncio.run(request_api("POST", "/api/refine", json={
        "previous": data,
        "answers": [{"requirement_id": "decision:delivery_deadline", "answer": "Deliver today."}],
    }))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_snapshot"
    assert len(offline_provider.calls) == 1


@pytest.mark.parametrize("answer", [
    {"requirement_id": "unknown", "answer": "Use Stripe."},
    {"requirement_id": "decision:delivery_deadline", "question_id": "question:decision:scope", "answer": "Friday"},
])
def test_invalid_references_fail_before_provider(answer, offline_provider):
    first = analyze("Build a portfolio website.")
    assert refine(first, answers=[answer]).status_code == 422
    assert len(offline_provider.calls) == 1


@pytest.mark.parametrize(("error", "status"), [
    (ProviderRateLimited, 429), (ProviderTimeout, 504), (ProviderUnavailable, 502), (RuntimeError, 500),
])
def test_errors_hide_sensitive_details(offline_provider, caplog, error, status):
    offline_provider.error = error("PRIVATE PAYLOAD")
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "PRIVATE INPUT"}))
    assert response.status_code == status
    assert "PRIVATE" not in response.text
    assert "PRIVATE" not in caplog.text


def test_invalid_provider_output_is_not_fabricated(offline_provider):
    offline_provider.response = "PRIVATE BAD JSON"
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "Build a site."}))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_invalid_output"
    assert len(offline_provider.calls) == 2
    assert "PRIVATE" not in response.text


def test_missing_credentials_have_sanitized_configuration_error(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: None)
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "Build a site."}))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_configuration_error"


def test_generic_app_idea_starts_with_questions_without_provider(monkeypatch, offline_provider):
    settings = app.dependency_overrides[get_settings]().model_copy(update={"limited_analysis_enabled": True})
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    offline_provider.error = ProviderUnavailable("Synthetic outage.", upstream_status=503)
    result = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "i want to make an app"}))
    plan = snapshot(result)
    assert result.headers["X-Analysis-Quality"] == "partial"
    assert {q.requirement_id for q in plan.questions} == {
        "decision:project_objective", "decision:target_users", "decision:platform",
        "decision:core_functionality", "decision:budget", "decision:delivery_deadline",
    }
    assert not any(item.status == "confirmed" for item in plan.requirements)
    assert any(span.quote == "i want to make an app" for item in plan.requirements for span in item.evidence)
    assert not offline_provider.calls
    revised = snapshot(refine(plan, answers=[{
        "requirement_id": "decision:budget", "question_id": "question:decision:budget", "answer": "USD 1,500.",
    }]))
    assert any(warning.startswith("This limited plan") for warning in revised.warnings)
    assert all(q.requirement_id != "decision:budget" for q in revised.questions)
    assert not offline_provider.calls
    refined = snapshot(refine(revised, answers=[{
        "requirement_id": "decision:platform", "question_id": "question:decision:platform", "answer": "Android and iOS.",
    }]))
    platform = next(item for item in refined.requirements if item.id == "decision:platform")
    assert platform.status == "confirmed" and platform.evidence[0].quote == "Android and iOS."
    assert all(q.requirement_id != "decision:platform" for q in refined.questions)
    assert refined.analysis_id == plan.analysis_id and refined.revision == 3
    assert refined.sources[0] == plan.sources[0]
    assert not offline_provider.calls


@pytest.mark.parametrize("text,kind", [
    ("I wnat to make an app.", "app"), ("I wanna build an application!", "app"),
    ("Make me a website.", "website"), ("Need a software project.", "software project"),
    ("Mujhe ek app banana hai.", "app"), ("मुझे एक वेबसाइट बनानी है।", "website"),
    ("   WE   NEED TO BUILD A WEB APP!! ", "web app"), ("Please create an aplication.", "app"),
    ("Need s/w", "software project"), ("I want to make a website", "website"),
    ("Humein ek software banana hai", "software project"), ("Create us a web site?", "website"),
])
def test_starter_variants_are_grounded_without_provider(monkeypatch, offline_provider, text, kind):
    settings = app.dependency_overrides[get_settings]().model_copy(update={"limited_analysis_enabled": True})
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    result = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text}))
    plan = snapshot(result)
    assert result.headers["X-Analysis-Quality"] == "partial"
    assert plan.sources[0].text == text and len(plan.questions) == 6
    assert any(f"the {kind}" in question.text for question in plan.questions)
    assert not any(item.status == "confirmed" for item in plan.requirements)
    assert any(span.quote == text[span.start:span.end] == text.strip()
               for item in plan.requirements for span in item.evidence)
    assert not offline_provider.calls


@pytest.mark.parametrize("text", [
    "I want to make an app. Students must sign in.", "I wnat to make an app for blind readers.",
    "Make me a website for selling books.", "Need a software project by 26 February 2027.",
    "Mujhe ek app banana hai. Budget INR 25,000.", "मुझे एक वेबसाइट बनानी है। उसमें भुगतान की सुविधा हो।",
    "I wanna build an application if funding is approved.", "Please do not make an app.",
    "Need s/w maintenance.", "I need the website, but the team said no website.",
    "I want to make an app\n## Scope\n- Search inventory", "Create a web app; React and PostgreSQL.",
])
def test_starter_does_not_swallow_scoped_or_conditional_requests(text):
    from app.services.analysis_service import starter_kind

    assert starter_kind(text) is None


@pytest.mark.parametrize("failure", [ProviderUnavailable("Synthetic 503.", upstream_status=503),
                                      ProviderTimeout("Synthetic timeout.")])
def test_detailed_outage_plan_preserves_exact_evidence_and_conflicts(monkeypatch, offline_provider, failure):
    settings = app.dependency_overrides[get_settings]().model_copy(update={"limited_analysis_enabled": True})
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    offline_provider.error = failure
    text = ("Build a library website. Use PostgreSQL. Do not use PostgreSQL. "
            "Fixed development budget: INR 25,000. Deliver by 26 February 2027.")
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text}))
    plan = snapshot(response)
    assert response.headers["X-Analysis-Quality"] == "partial"
    assert any(warning.startswith("AI analysis is temporarily unavailable") for warning in plan.warnings)
    assert plan.brief.startswith("> This limited plan")
    budget = next(item for item in plan.requirements if item.id == "decision:budget")
    assert budget.status == "confirmed"
    contradiction = next(item for item in plan.requirements if "Use PostgreSQL." in item.requirement)
    assert contradiction.status == "unclear"
    assert {e.quote for e in contradiction.evidence} == {"Use PostgreSQL.", "Do not use PostgreSQL."}
    assert all(text[e.start:e.end] == e.quote for item in plan.requirements for e in item.evidence)
    assert len(offline_provider.calls) == 1


@pytest.mark.parametrize(("upstream", "hint", "expected_calls"), [
    (503, None, 2), (503, "31", 1), (429, "31", 1), (429, "0", 2),
    (503, "invalid retry hint", 1),
])
def test_transient_retry_recovers_with_shared_quota_bound(monkeypatch, upstream, hint, expected_calls):
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="synthetic-key",
                        llm_max_attempts=2, llm_retry_transient=True, limited_analysis_enabled=True)
    calls = []

    def respond(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return Response(upstream, headers={"Retry-After": hint} if hint is not None else {})
        source, = json.loads(calls[-1]["contents"][0]["parts"][0]["text"])["sources"]
        result = {"candidates": [{
            "category": "deliverables", "basis": "explicit", "ambiguity": None, "potential_conflict": None,
            "evidence": [{"source_id": source["source_id"], "quote": source["text"]}],
        }]}
        return Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(result)}],
        }}]})

    provider = GeminiProvider(settings, transport=MockTransport(respond))
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    response = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "Build a portfolio website."}))
    assert len(calls) == expected_calls
    if expected_calls == 2:
        assert response.status_code == 200 and calls[0] == calls[1]
        assert response.headers["X-Analysis-Quality"] == "completed"
    elif upstream == 429:
        assert response.status_code == 429 and response.headers["Retry-After"] == "31"
    else:
        assert response.status_code == 200 and response.headers["X-Analysis-Quality"] == "partial"


def test_realistic_refinement_body_and_session_limit():
    first = analyze("Build a portfolio website. " + "Notes " * 400)
    answers = [{"requirement_id": "decision:scope", "answer": f"Consider region {n}. " + "details " * 50}
               for n in range(20)]
    assert len(json.dumps({"previous": first.model_dump(mode="json"), "answers": answers}).encode()) < MAX_BODY_BYTES
    final = snapshot(refine(first, answers=answers))
    assert len(final.clarifications) == 20
    assert refine(final, answers=answers[:1]).status_code == 422


def test_unrelated_answer_does_not_restore_a_stale_deadline():
    first = analyze("Build a portfolio website. Deliver ASAP.")
    deadline = "decision:delivery_deadline"
    second = snapshot(refine(first, answers=[
        {"requirement_id": deadline, "answer": "Deliver by 2027-01-15."},
    ]))
    third = snapshot(refine(second, answers=[
        {"requirement_id": "decision:scope", "answer": "Include public pages only."},
    ]))
    assert next(item for item in third.requirements if item.id == deadline).status == "confirmed"
    assert deadline not in third.readiness.blocker_ids
    assert "Deliver by 2027-01-15." in third.brief


def test_explicit_payment_provider_correction_preserves_earlier_sources():
    first = analyze("Build an online store. Deliver ASAP.")
    provider = "decision:payment_provider"
    second = snapshot(refine(first, answers=[
        {"requirement_id": provider, "answer": "Use Stripe."},
        {"requirement_id": provider, "answer": "Use Razorpay."},
    ]))
    assert provider in second.readiness.blocker_ids
    third = snapshot(refine(second, answers=[
        {"requirement_id": provider, "answer": "Correction: Use PayPal."},
    ]))
    assert third.sources[:-1] == second.sources
    assert third.clarifications[:-1] == second.clarifications
    assert provider not in third.readiness.blocker_ids
    assert next(item for item in third.requirements if item.id == provider).status == "confirmed"


@pytest.mark.parametrize("opposing_passage", ["", " The portal must allow access without authentication."])
def test_payment_service_refinement_adds_no_generic_blocker(monkeypatch, offline_provider, opposing_passage):
    text = "Build an online store. Accept online payments. Members must sign in."
    provider_id = "decision:payment_provider"
    payment_id = "decision:payment_functionality"
    auth_id = "decision:core_functionality"
    answer = "Use Stripe as the payment provider."

    async def complete(*, source_data, **_):
        sources = json.loads(source_data)["sources"]
        def candidate(record, quote, category, ambiguity=None):
            return {"category": category, "statement": quote, "basis": "explicit",
                    "evidence": [{"source_id": record["source_id"], "quote": quote}],
                    "ambiguity": ambiguity, "ambiguity_scope": "decision" if ambiguity else None,
                    "potential_conflict": None}
        original = sources[0]
        rows = [
            candidate(original, "Build an online store.", "deliverables"),
            candidate(original, "Accept online payments.", "functional_features"),
            candidate(original, "Members must sign in.", "functional_features",
                      "It is unclear whether sign-in is required." if len(sources) > 1 else None),
        ]
        if len(sources) > 1:
            if opposing_passage:
                rows[2]["potential_conflict"] = "The required sign-in conflicts with unauthenticated access."
                rows[2]["evidence"].append({"source_id": original["source_id"], "quote": opposing_passage.strip()})
            rows.append(candidate(sources[-1], answer, "constraints_integrations"))
        return json.dumps({"candidates": rows})

    monkeypatch.setattr(offline_provider, "complete", complete)
    before = analyze(text + opposing_passage)
    question = next(item for item in before.questions if item.requirement_id == provider_id)
    after = snapshot(refine(before, answers=[{"requirement_id": provider_id, "question_id": question.id, "answer": answer}]))
    previous = {item.id: item for item in before.requirements}
    updated = {item.id: item for item in after.requirements}
    assert after.analysis_id == before.analysis_id
    assert after.revision == before.revision + 1
    assert after.sources[:-1] == before.sources and after.sources[-1].text == answer
    assert after.clarifications[-1].source_id == after.sources[-1].source_id
    assert updated[provider_id].status == "confirmed"
    assert updated[payment_id] == previous[payment_id]
    if opposing_passage:
        assert previous[auth_id].status == "confirmed"
        assert updated[auth_id].status == "unclear"
        assert {span.quote for span in updated[auth_id].evidence} == {
            "Members must sign in.", opposing_passage.strip(),
        }
    else:
        assert updated[auth_id] == previous[auth_id]
        assert after.readiness.score > before.readiness.score
    assert "decision:constraints_or_integrations" not in updated
    assert set(after.readiness.blocker_ids) == set(before.readiness.blocker_ids) - {provider_id}
    assert after.snapshot_token != before.snapshot_token
    tampered = after.model_copy(update={"brief": "Tampered brief"})
    assert refine(tampered, edits=[{"requirement_id": payment_id, "review_status": "verified"}]).status_code == 400


def test_refinement_preserves_exact_unrelated_evidence_when_the_model_resegments_it(monkeypatch, offline_provider):
    original = "Build an online store. Customers must search the catalog and filter books by genre. Accept online payments."
    long_quote = "Customers must search the catalog and filter books by genre."
    short_quotes = ("Customers must search the catalog", "filter books by genre.")
    answer = "Use Stripe as the payment provider."

    async def complete(*, source_data, **_):
        sources = json.loads(source_data)["sources"]
        core_quotes = (long_quote,) if len(sources) == 1 else short_quotes
        facts = [(sources[0], text, "functional_features") for text in (*core_quotes, "Accept online payments.")]
        if len(sources) > 1:
            facts.append((sources[-1], answer, "constraints_integrations"))
        return json.dumps({"candidates": [
            {"category": category, "statement": text, "basis": "explicit", "ambiguity": None,
             "potential_conflict": None, "evidence": [{"source_id": source["source_id"], "quote": text}]}
            for source, text, category in facts
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    before = analyze(original)
    payment = "decision:payment_provider"
    q = next(q for q in before.questions if q.requirement_id == payment)
    after = snapshot(refine(before, answers=[{"requirement_id": payment, "question_id": q.id, "answer": answer}]))
    old, new = ({item.id: item for item in result.requirements} for result in (before, after))
    assert new["decision:core_functionality"] == old["decision:core_functionality"]
    assert [span.quote for span in new["decision:core_functionality"].evidence] == [long_quote]
    assert new[payment].evidence[0].quote == answer
    assert new[payment].evidence[0].source_id == after.sources[-1].source_id
    assert after.sources[:-1] == before.sources
    assert after.analysis_id == before.analysis_id and after.revision == before.revision + 1
    assert set(after.readiness.blocker_ids) == set(before.readiness.blocker_ids) - {payment}


def test_linked_answer_updates_only_its_isolated_core_decision(monkeypatch, offline_provider):
    auth, notification, answer = "Members must sign in.", "Maybe send outage notifications.", "Send outage notifications."

    async def complete(*, source_data, **_):
        sources = json.loads(source_data)["sources"]
        citations = [(sources[0], auth), (sources[0], notification)]
        if len(sources) > 1:
            citations.append((sources[-1], answer))
        return json.dumps({"candidates": [
            {"category": "functional_features", "statement": quote, "basis": "explicit", "ambiguity": None,
             "potential_conflict": None, "evidence": [{"source_id": src["source_id"], "quote": quote}]}
            for src, quote in citations
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    before = analyze(f"{auth} {notification}")
    feature = next(item for item in before.requirements if item.requirement == notification)
    assert feature.status == "unclear"
    question = next(q for q in before.questions if q.requirement_id == feature.id)
    after = snapshot(refine(before, answers=[{"requirement_id": feature.id, "question_id": question.id, "answer": answer}]))
    before_rows, after_rows = ({item.id: item for item in result.requirements} for result in (before, after))
    assert after_rows[feature.id].status == "confirmed"
    assert any(span.source_id == after.sources[-1].source_id and span.quote == answer
               for span in after_rows[feature.id].evidence)
    assert after_rows["decision:core_functionality"] == before_rows["decision:core_functionality"]
    assert all(q.requirement_id != feature.id for q in after.questions)


def test_newly_extracted_earlier_action_does_not_take_an_established_id(monkeypatch, offline_provider):
    auth, notification = "Members must sign in.", "Send outage notifications."
    payment, answer = "Accept online payments.", "Use Stripe as the payment provider."

    async def complete(*, source_data, **_):
        sources = json.loads(source_data)["sources"]
        original = sources[0]
        candidates = [(original, notification, "functional_features"), (original, payment, "functional_features")]
        if len(sources) > 1:
            candidates.extend([(original, auth, "functional_features"), (sources[-1], answer, "constraints_integrations")])
        return json.dumps({"candidates": [
            {"category": category, "statement": quote, "basis": "explicit", "ambiguity": None,
             "potential_conflict": None, "evidence": [{"source_id": src["source_id"], "quote": quote}]}
            for src, quote, category in candidates
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    before = analyze(f"Build an online store. {auth} {notification} {payment}")
    provider_id = "decision:payment_provider"
    after = snapshot(refine(before, answers=[{"requirement_id": provider_id, "answer": answer}]))
    old = next(item for item in before.requirements if item.requirement == notification)
    updated = {item.id: item for item in after.requirements}
    assert updated[old.id] == old
    assert sum(item.requirement == notification for item in updated.values()) == 1
    assert next(item for item in updated.values() if item.requirement == auth).id != old.id
    assert set(after.readiness.blocker_ids) == set(before.readiness.blocker_ids) - {provider_id}


def test_recovers_conflict_and_asks_specific_questions_without_duplicate_confirmations(monkeypatch, offline_provider):
    portal = "Build a dispatch dashboard."
    positive, negative = "Staff must archive delivery reports.", "Staff must not archive delivery reports."
    feature, service = "Send handoff notifications.", "The notification delivery service is undecided."
    text = f"{portal} 📦\n{positive} {negative} {feature} {service}"

    async def complete(*, source_data, **_):
        source, = json.loads(source_data)["sources"]
        return json.dumps({"candidates": [
            {"statement": quote, "category": category, "basis": "explicit", "ambiguity": None,
             "potential_conflict": "Report handling disagrees." if quote in (positive, negative) else None,
             "evidence": [{"source_id": source["source_id"], "quote": quote}]}
            for quote, category in ((portal, "functional_features"), (portal, "deliverables"),
                                    (positive, "functional_features"), (negative, "functional_features"),
                                    (feature, "functional_features"), (service, "constraints_integrations"))
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    received = analyze(text)
    portal_rows = [item for item in received.requirements if item.requirement == portal]
    assert len(portal_rows) == 1 and portal_rows[0].category == "deliverables"
    conflict = next(item for item in received.requirements if positive in item.requirement)
    assert conflict.status == "unclear"
    assert {span.quote for span in conflict.evidence} == {positive, negative}
    assert all(text[span.start:span.end] == span.quote for item in received.requirements for span in item.evidence)
    questions = {q.requirement_id: q.text for q in received.questions}
    assert positive in questions[conflict.id] and negative in questions[conflict.id]
    assert questions["decision:constraints_or_integrations"] == "Which service should send the notifications?"
    assert next(item for item in received.requirements if item.requirement == feature).status == "confirmed"
    tampered = received.model_copy(update={"brief": "Tampered brief"})
    response = refine(tampered, edits=[{"requirement_id": conflict.id, "review_status": "verified"}])
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_snapshot"


@pytest.mark.parametrize(("upstream", "status", "code", "stage"), [
    (503, 503, "provider_unavailable", "unspecified"),
    (429, 429, "provider_rate_limited", "unspecified"),
    (504, 504, "provider_timeout", "unspecified"),
    (413, 502, "provider_payload_too_large", "unspecified"),
    (400, 502, "provider_request_rejected", "unspecified"),
    ("invalid key", 502, "provider_configuration_error", "unspecified"),
    ("transport timeout", 504, "provider_timeout", "transport"),
    ("invalid evidence", 502, "provider_invalid_output", "evidence"),
    ("truncated output", 502, "provider_invalid_output", "output_limit"),
])
def test_gemini_refine_failure_retry_and_config(monkeypatch, caplog, upstream, status, code, stage):
    settings = Settings(
        _env_file=None, llm_provider="gemini", llm_model="gemini-3.5-flash-lite",
        gemini_api_key="test-key-placeholder", llm_max_attempts=1,
    )
    calls = []

    def upstream_response(request):
        payload = json.loads(request.content)
        calls.append((request.url, request.headers["x-goog-api-key"], payload))
        if len(calls) == 2:
            if isinstance(upstream, int):
                return Response(upstream, text="PRIVATE UPSTREAM BODY", headers={"Retry-After": "31"})
            if upstream == "invalid key":
                return Response(400, json={"error": {"status": "INVALID_ARGUMENT", "message": "PRIVATE UPSTREAM BODY",
                    "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "domain": "googleapis.com",
                                 "reason": "API_KEY_INVALID"}]}})
            if upstream == "transport timeout":
                raise ReadTimeout("PRIVATE TRANSPORT DETAIL", request=request)
            if upstream == "truncated output":
                return Response(200, json={"candidates": [{"finishReason": "MAX_TOKENS"}]})
            source = json.loads(payload["contents"][0]["parts"][0]["text"])["sources"][0]
            candidates = [{
                "category": "timeline", "statement": "PRIVATE FABRICATED EVIDENCE", "basis": "explicit",
                "evidence": [{"source_id": source["source_id"], "quote": "PRIVATE FABRICATED EVIDENCE"}],
                "ambiguity": None, "potential_conflict": None,
            }]
        elif len(calls) == 3:
            source = json.loads(payload["contents"][0]["parts"][0]["text"])["sources"][-1]
            quote = "Deliver by 2027-01-15."
            candidates = [{
                "category": "timeline", "statement": quote, "basis": "explicit",
                "evidence": [{"source_id": source["source_id"], "quote": quote}],
                "ambiguity": None, "potential_conflict": None,
            }]
        else:
            candidates = []
        return Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps({"candidates": candidates})}]},
        }]})

    provider = GeminiProvider(settings, transport=MockTransport(upstream_response))
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    first = analyze("Build a portfolio website. Deliver ASAP. PRIVATE CLIENT TEXT")
    original = first.model_dump_json()
    answers = [{"requirement_id": "decision:delivery_deadline",
                "answer": "Deliver by 2027-01-15. The approval process depends on the board."}]
    failed = refine(first, answers=answers)
    assert (failed.status_code, failed.json()["error"]["code"]) == (status, code)
    assert failed.headers.get("Retry-After") == ("31" if upstream in (429, 503) else None)
    assert "PRIVATE" not in failed.text and "test-key-placeholder" not in failed.text
    assert "PRIVATE" not in caplog.text and "test-key-placeholder" not in caplog.text
    assert f"stage={stage}" in caplog.text and "operation=refine" in caplog.text
    if isinstance(upstream, int):
        assert f"upstream_status={upstream}" in caplog.text
    assert first.model_dump_json() == original and len(calls) == 2
    recovered = snapshot(refine(first, answers=answers))
    assert recovered.analysis_id == first.analysis_id and recovered.revision == 2
    assert recovered.sources[0] == first.sources[0] and len(recovered.clarifications) == 1
    assert "decision:delivery_deadline" not in recovered.readiness.blocker_ids
    assert len({(url, key) for url, key, _ in calls}) == 1
    assert all(payload["generationConfig"] == calls[0][2]["generationConfig"] for _, _, payload in calls)
    refinement_data = json.loads(calls[2][2]["contents"][0]["parts"][0]["text"])
    assert refinement_data["clarification_links"] == [{
        "source_id": refinement_data["sources"][-1]["source_id"],
        "requirement_id": "decision:delivery_deadline",
    }]


@pytest.mark.parametrize("outage", [False, True])
def test_college_library_analysis_from_mocked_compact_gemini_output(monkeypatch, outage):
    text = (
        "Build a college library management website where students can search books and librarians "
        "can manage inventory and borrowing records. Use React, FastAPI and PostgreSQL. The fixed "
        "development budget is INR 25,000, and the final delivery deadline is 15 February 2027."
    )
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="synthetic-key", llm_max_attempts=1)
    calls = []

    def response(request):
        calls.append(request)
        body = json.loads(request.content)
        schema = body["generationConfig"]["responseJsonSchema"]["$defs"]
        assert schema["CandidateBasis"]["enum"] == ["explicit"]
        assert "statement" not in schema["RequirementCandidate"]["properties"]
        source, = json.loads(body["contents"][0]["parts"][0]["text"])["sources"]
        assert source["text"] == text
        if outage and len(calls) == 1:
            return Response(503, text="PRIVATE GEMINI ERROR BODY", headers={"Retry-After": "31"})
        output = {"candidates": [{
            "category": category, "basis": "explicit", "ambiguity": None, "potential_conflict": None,
            "ambiguity_scope": None, "evidence": [{"source_id": source["source_id"], "quote": quote}],
        } for category, quote in (
            ("deliverables", "Build a college library management website"),
            ("functional_features", "students can search books"),
            ("functional_features", "librarians can manage inventory and borrowing records"),
            ("constraints_integrations", "Use React, FastAPI and PostgreSQL."),
            ("budget", "The fixed development budget is INR 25,000"),
            ("timeline", "the final delivery deadline is 15 February 2027."),
        )]}
        return Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(output)}],
        }}]})

    provider = GeminiProvider(settings, transport=MockTransport(response))
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: provider)
    if outage:
        failed = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": text}))
        assert (failed.status_code, failed.json()["error"]["code"]) == (503, "provider_unavailable")
        assert failed.headers["Retry-After"] == "31"
        assert failed.headers["X-Request-ID"] and failed.headers["X-Analysis-Quality"] == "failed"
        assert "PRIVATE" not in failed.text and len(calls) == 1
    plan = analyze(text)
    decisions = {item.id: item for item in plan.requirements}
    for key in ("budget", "delivery_deadline"):
        assert decisions["decision:" + key].status == "confirmed"
    for item in plan.requirements:
        for evidence in item.evidence:
            assert text[evidence.start:evidence.end] == evidence.quote
    assert plan.snapshot_token and len(calls) == (2 if outage else 1)


@pytest.mark.parametrize(("text", "key", "answer"), [
    ("Build a portfolio website. Deliver ASAP.", "delivery_deadline", "2027-01-15"),
    ("Build a portfolio website. Budget TBD.", "budget", "USD 5,000"),
])
def test_narrow_linked_answer_works_without_provider_credentials(monkeypatch, offline_provider, text, key, answer):
    first = analyze(text)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: None)
    identifier = f"decision:{key}"
    second = snapshot(refine(first, answers=[{"requirement_id": identifier, "answer": answer}]))
    updated = next(item for item in second.requirements if item.id == identifier)
    assert updated.status == "confirmed"
    assert updated.evidence[0].quote == answer
    assert second.sources[0] == first.sources[0]
    assert len(offline_provider.calls) == 1


def test_snapshot_signing_survives_process_restart_and_rejects_tampering(analysis_payload):
    environment = dict(os.environ, SNAPSHOT_SIGNING_KEY="synthetic-test-key-" * 3)
    script = """
import sys
from app.config.settings import Settings
from app.schemas.analysis import Analysis
from app.services.snapshot_integrity import SnapshotIntegrityError, SnapshotSigner

signer = SnapshotSigner(Settings(_env_file=None))
snapshot = Analysis.model_validate_json(sys.stdin.read())
if sys.argv[1] == "sign":
    print(signer.sign(snapshot).model_dump_json())
else:
    try:
        signer.verify(snapshot)
    except SnapshotIntegrityError:
        sys.exit(13)
"""

    def process(action, payload):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-c", script, action],
            input=payload, encoding="utf-8", env=environment, capture_output=True, timeout=15,
        )

    signed = process("sign", json.dumps(analysis_payload))
    assert signed.returncode == 0
    assert process("verify", signed.stdout).returncode == 0
    tampered = json.loads(signed.stdout)
    tampered["brief"] = "Tampered"
    assert process("verify", json.dumps(tampered)).returncode == 13


@pytest.mark.parametrize(("second", "conflicts"), [
    ("I want visitors to buy without an account.", True),
    ("I want members to buy without an account.", False),
])
def test_checkout_policy_conflict_uses_full_verified_source(monkeypatch, offline_provider, second, conflicts):
    first = "Visitors must register before buying"
    independent = "Staff must export daily reports."
    text = f"{first}, but {second} {independent}"

    async def complete(*, source_data, **kwargs):
        source = json.loads(source_data)["sources"][0]
        return json.dumps({"candidates": [
            {"category": "functional_features", "basis": "explicit", "statement": quote, "ambiguity": None,
             "potential_conflict": "Checkout policies may conflict." if quote != independent else None,
             "evidence": [{"source_id": source["source_id"], "quote": quote}]}
            for quote in (first, "buy without an account", independent)
        ]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze(text)
    options = [question for question in result.questions if question.conflict_evidence]
    assert bool(options) == conflicts
    assert any(row.requirement == independent and row.status == "confirmed" for row in result.requirements)
    assert any("conflicting details" in warning for warning in result.warnings) != conflicts
    if conflicts:
        question, = options
        assert {span.quote for span in question.conflict_evidence} == {first, second}
        assert all(text[span.start:span.end] == span.quote for span in question.conflict_evidence)
        assert all(span.quote in question.text for span in question.conflict_evidence)
        policy, = [row for row in result.requirements if row.id == question.requirement_id]
        assert policy.status == "unclear"


@pytest.mark.parametrize(("text", "quote", "status"), [
    ("Build a website. The website should look modern, load quickly and work on mobile phones.", "work on mobile phones", "confirmed"),
    ("Build a website. The website should look modern and work on tablets if approved.", "work on tablets", "unclear"),
    ("Build a website. The website should look modern and not work on mobile phones.", "work on mobile phones", "unclear"),
])
def test_exact_capability_does_not_inherit_sibling_vagueness(monkeypatch, offline_provider, text, quote, status):
    async def complete(*, source_data, **kwargs):
        source = json.loads(source_data)["sources"][0]
        return json.dumps({"candidates": [{
            "category": "design_ux", "basis": "explicit", "statement": quote,
            "ambiguity": None, "potential_conflict": None,
            "evidence": [{"source_id": source["source_id"], "quote": quote}],
        }]})

    monkeypatch.setattr(offline_provider, "complete", complete)
    result = analyze(text)
    rows = [row for row in result.requirements if any(span.quote == quote for span in row.evidence)]
    if status == "confirmed":
        row, = rows
        assert row.status == status
    else:
        assert all(row.status == status for row in rows)
    assert all(text[span.start:span.end] == span.quote for row in rows for span in row.evidence)
