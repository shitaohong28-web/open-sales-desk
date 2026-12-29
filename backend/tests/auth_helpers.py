"""Shared JWT login helpers for unittest and pytest integration suites."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.password import hash_password
from app.models import User

import secrets
TEST_PASSWORD = secrets.token_urlsafe(24)


def seed_test_user(
    session_factory,
    username: str,
    role: str,
    *,
    status: str = "ACTIVE",
) -> int:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                display_name=username.replace("-", " ").title(),
                email=f"{username}@example.test",
                role=role,
                status=status,
                password_hash=hash_password(TEST_PASSWORD),
                token_version=0,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return user.id


def login_headers(
    client: TestClient,
    username: str,
    password: str = TEST_PASSWORD,
) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        data={"username": username, "password": password},
    )
    if response.status_code != 200:
        raise AssertionError(
            f"JWT login failed for {username}: "
            f"{response.status_code} {response.text}"
        )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def authenticate_client(client: TestClient, username: str) -> TestClient:
    client.headers.update(login_headers(client, username))
    return client
