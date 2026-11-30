"""
Verification for Self-Service Delete Account feature.
"""

from __future__ import annotations

import os
import sys
import uuid
import httpx

BASE_URL = os.environ.get("CLEMENTINE_BASE_URL", "http://127.0.0.1:8787")


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


async def main() -> None:
    print(f"Running Delete Account verification against {BASE_URL}...")
    test_id = uuid.uuid4().hex[:8]
    username = f"del_user_{test_id}"
    password = "SecurePassword123!"

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # 1. Register test user
        reg_res = await client.post(
            "/api/auth/register",
            json={"username": username, "password": password},
        )
        if reg_res.status_code != 200:
            fail(f"Registration failed: {reg_res.status_code} {reg_res.text}")
        token = reg_res.json().get("access_token")
        if not token:
            fail("Missing access_token in registration response")
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Verify /api/auth/me returns valid user
        me_res = await client.get("/api/auth/me", headers=headers)
        if me_res.status_code != 200:
            fail(f"GET /api/auth/me failed: {me_res.status_code}")
        user_id = me_res.json()["user_id"]
        print(f"Registered test user {username} ({user_id})")

        # 3. Attempt account deletion with incorrect password
        bad_pass_res = await client.request(
            "DELETE",
            "/api/profile/me",
            headers=headers,
            json={"password": "WrongPassword!"},
        )
        if bad_pass_res.status_code not in (401, 403):
            fail(f"Expected 401/403 for wrong password, got {bad_pass_res.status_code}: {bad_pass_res.text}")
        print("OK: Incorrect password correctly rejected with 401/403")

        # 4. Attempt account deletion with correct password
        del_res = await client.request(
            "DELETE",
            "/api/profile/me",
            headers=headers,
            json={"password": password},
        )
        if del_res.status_code != 200:
            fail(f"DELETE /api/profile/me failed with valid password: {del_res.status_code} {del_res.text}")
        data = del_res.json()
        if not data.get("deleted"):
            fail(f"Expected deleted: True, got {data}")
        print("OK: Account successfully deleted")

        # 5. Verify user is deleted by trying to access /api/auth/me
        after_me_res = await client.get("/api/auth/me", headers=headers)
        if after_me_res.status_code != 401:
            fail(f"Expected 401 after deletion, got {after_me_res.status_code}: {after_me_res.text}")
        print("OK: Auth token invalidated and user not found")

        # 6. Verify login with deleted account fails
        login_res = await client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        if login_res.status_code != 401:
            fail(f"Expected 401 on login for deleted user, got {login_res.status_code}")
        print("OK: Login rejected for deleted user")

    print("ALL DELETE ACCOUNT VERIFICATION TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
