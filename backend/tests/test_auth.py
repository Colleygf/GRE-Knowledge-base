import pytest

REGISTER = {
    "username": "alice",
    "password": "password123",
    "display_name": "Alice",
}


async def _register(client, **overrides):
    payload = {**REGISTER, **overrides}
    return await client.post("/api/v1/auth/register", json=payload)


async def _login(client, username="alice", password="password123"):
    return await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )


@pytest.mark.asyncio
async def test_register_login_me_profile_logout(client):
    response = await _register(client)
    assert response.status_code == 201
    assert response.json()["data"]["username"] == "alice"
    assert response.json()["data"]["role"] == "learner"
    assert response.json()["data"]["daily_limit"] == 20

    duplicate = await _register(client)
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "AUTH_USERNAME_EXISTS"

    wrong = await _login(client, password="wrong-password")
    assert wrong.status_code == 401

    login = await _login(client)
    assert login.status_code == 200
    token = login.json()["data"]["token"]
    assert token
    headers = {"Authorization": f"Bearer {token}"}

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["username"] == "alice"

    updated = await client.patch(
        "/api/v1/profile", headers=headers, json={"daily_limit": 30, "paused": True}
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["daily_limit"] == 30
    assert updated.json()["data"]["paused"] is True

    paused = await client.post(
        "/api/v1/profile/pause", headers=headers, json={"paused": False}
    )
    assert paused.status_code == 200
    assert paused.json()["data"]["paused"] is False

    logout = await client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 204

    after_logout = await client.get("/api/v1/auth/me", headers=headers)
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_login_lockout_after_five_failures(client):
    await _register(client)
    for _ in range(5):
        response = await _login(client, password="wrong-password")
        assert response.status_code == 401
    locked = await _login(client, password="wrong-password")
    assert locked.status_code == 429
    assert locked.json()["code"] == "AUTH_LOCKED"


@pytest.mark.asyncio
async def test_validation_and_unauthorized(client):
    short = await _register(client, password="short")
    assert short.status_code == 422
    assert short.json()["code"] == "VALIDATION_ERROR"

    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "UNAUTHENTICATED"


@pytest.mark.asyncio
async def test_profile_daily_limit_bounds(client):
    await _register(client)
    login = await _login(client)
    headers = {"Authorization": f"Bearer {login.json()['data']['token']}"}
    invalid = await client.patch("/api/v1/profile", headers=headers, json={"daily_limit": 0})
    assert invalid.status_code == 422
