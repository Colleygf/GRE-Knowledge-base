import pytest


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "OK"
    assert body["data"]["status"] == "ok"
    assert body["request_id"]


@pytest.mark.asyncio
async def test_ready(client):
    response = await client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json()["data"]["database"] == "up"
