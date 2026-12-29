"""Auth flow: default admin login, token validation, guarded-route 401."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from services import auth_service


def test_login_with_default_admin_succeeds(api_client):
    response = api_client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "TestPassword123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert "access_token" in body


def test_login_with_wrong_password_returns_401(api_client):
    response = api_client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "WrongPassword123"},
    )
    assert response.status_code == 401


def test_me_without_token_returns_401(api_client):
    response = api_client.get("/api/auth/me")
    assert response.status_code == 401


def test_me_with_valid_token_returns_user(api_client):
    login = api_client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "TestPassword123"},
    )
    token = login.json()["access_token"]

    response = api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["username"] == "admin"


def _claims(**overrides):
    return {
        "sub": "admin",
        "role": "admin",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        **overrides,
    }


@pytest.mark.parametrize(
    "make_token",
    [
        lambda key: jwt.encode(
            _claims(exp=datetime.now(UTC) - timedelta(minutes=1)), key, algorithm="HS256"
        ),
        lambda key: jwt.encode(_claims(), key + "-other", algorithm="HS256"),
        lambda key: jwt.encode(_claims(), key + key, algorithm="HS512"),
        lambda key: jwt.encode(_claims(), None, algorithm="none"),
        lambda key: jwt.encode(_claims(), key, algorithm="HS256")[:-4],
        lambda key: "not-a-token",
    ],
    ids=["expired", "wrong-key", "wrong-algorithm", "unsigned", "truncated", "garbage"],
)
def test_me_rejects_invalid_tokens(api_client, make_token):
    token = make_token(auth_service.SECRET_KEY)

    response = api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
