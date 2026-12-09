"""对真实 PostgreSQL 做一次最小闭环冒烟测试。

在 backend 目录运行：
    E:\\pycode\\个人知识库\\.conda\\gre-kb\\python.exe scripts\\smoke_auth.py
"""
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient

from app.main import app


async def main() -> int:
    username = f"smoke_{uuid.uuid4().hex[:10]}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        register = await client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "password123", "display_name": "冒烟用户"},
        )
        print("register", register.status_code, register.json().get("code"))
        if register.status_code != 201:
            print(register.text)
            return 1

        login = await client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "password123"},
        )
        print("login", login.status_code, login.json().get("code"))
        if login.status_code != 200:
            print(login.text)
            return 1
        token = login.json()["data"]["token"]
        headers = {"Authorization": f"Bearer {token}"}

        me = await client.get("/api/v1/auth/me", headers=headers)
        print("me", me.status_code, me.json().get("data", {}).get("username"))

        profile = await client.patch(
            "/api/v1/profile", headers=headers, json={"daily_limit": 25}
        )
        print("profile", profile.status_code, profile.json().get("data", {}).get("daily_limit"))

        logout = await client.post("/api/v1/auth/logout", headers=headers)
        print("logout", logout.status_code)

        after = await client.get("/api/v1/auth/me", headers=headers)
        print("after_logout", after.status_code, after.json().get("code"))
        return 0 if after.status_code == 401 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
