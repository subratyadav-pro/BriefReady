import asyncio

from httpx import ASGITransport, AsyncClient

from app.main import app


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


def test_valid_analyze_and_refine_have_explicit_unimplemented_response(analysis_payload):
    analyze = asyncio.run(request_api("POST", "/api/analyze", json={"request_text": "Build a site."}))
    refine = asyncio.run(request_api("POST", "/api/refine", json={
        "previous": analysis_payload, "answers": [{"requirement_id": "deadline", "answer": "June."}],
    }))
    for response in (analyze, refine):
        assert response.status_code == 501
        assert response.json()["error"]["code"] == "analysis_not_implemented"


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


def test_openapi_documents_success_and_placeholder_contracts():
    response = asyncio.run(request_api("GET", "/openapi.json"))
    paths = response.json()["paths"]
    for path, schema in (("/api/analyze", "AnalyzeRequest"), ("/api/refine", "RefineRequest")):
        operation = paths[path]["post"]
        request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
        assert request_schema["$ref"].endswith(f"/{schema}")
        responses = operation["responses"]
        assert responses["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/Analysis")
        assert responses["501"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")


def test_body_limit_accepts_exactly_128_kib():
    body = b'{"request_text":"Build a site."}'
    response = asyncio.run(request_api(
        "POST", "/api/analyze", content=body.ljust(128 * 1024),
        headers={"Content-Type": "application/json"},
    ))
    assert response.status_code == 501


def test_malformed_json_has_normalized_error():
    response = asyncio.run(request_api(
        "POST", "/api/analyze", content=b'{"request_text":',
        headers={"Content-Type": "application/json"},
    ))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
