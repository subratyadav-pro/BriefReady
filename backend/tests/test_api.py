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
