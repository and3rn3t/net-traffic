"""Every route needs a login unless it is named as open."""

import re

import pytest
from starlette.websockets import WebSocketDisconnect

from main import app
from models.auth import APIKeyCreate, UserCreate, UserRole
from utils.auth_dependencies import OPEN_PATHS, WS_PROTOCOL, WS_TOKEN_PREFIX
from utils.config import config

CLOSED_ROUTES = [
    (method.upper(), path)
    for path, methods in app.openapi()["paths"].items()
    if path not in OPEN_PATHS
    for method in methods
]


def test_the_route_list_is_real():
    """Guards the tests below against passing on an empty list."""
    assert len(CLOSED_ROUTES) > 50
    assert ("POST", "/api/maintenance/cleanup") in CLOSED_ROUTES
    assert OPEN_PATHS == {"/", "/api/health", "/api/auth/login"}


def test_every_closed_route_refuses_without_login(api_client):
    answers = {
        f"{method} {path}": api_client.request(method, re.sub(r"{[^}]+}", "x", path)).status_code
        for method, path in CLOSED_ROUTES
    }
    assert {route: status for route, status in answers.items() if status != 401} == {}


@pytest.mark.parametrize("path", ["/api/devices/", "//api/devices", "/api/health/storage"])
def test_similar_paths_do_not_slip_through(api_client, path):
    assert api_client.get(path).status_code in (401, 404)


def test_open_health_says_only_that_it_runs(api_client):
    response = api_client.get("/api/health")
    assert response.status_code == 200
    assert set(response.json()) == {"status", "timestamp"}


def test_health_has_details_when_signed_in(auth_client):
    assert {"capture", "database", "services"} <= set(auth_client.get("/api/health").json())


async def _user(service, role: UserRole, username: str):
    return await service.create_user(
        UserCreate(
            username=username,
            email=f"{username}@example.com",
            password="TestPassword123",
            role=role,
        )
    )


def _api_key(client, role: UserRole, username: str = "someone") -> str:
    """Create a user with *role* inside the app's own event loop and return an API key."""
    import state

    async def create() -> str:
        user = await _user(state.auth_service, role, username)
        _, key = await state.auth_service.create_api_key(user.id, APIKeyCreate(name="test"))
        return key

    return client.portal.call(create)


def test_api_key_alone_signs_in(api_client):
    headers = {"X-API-Key": _api_key(api_client, UserRole.VIEWER)}
    assert api_client.get("/api/devices", headers=headers).status_code == 200
    assert api_client.get("/api/auth/me", headers=headers).json()["username"] == "someone"


def test_wrong_api_key_is_refused(api_client):
    assert api_client.get("/api/devices", headers={"X-API-Key": "nti_wrong"}).status_code == 401


def test_disabled_user_is_refused(auth_client):
    key = _api_key(auth_client, UserRole.ADMIN)
    assert auth_client.patch("/api/auth/users/someone", json={"disabled": True}).status_code == 200
    del auth_client.headers["Authorization"]
    assert auth_client.get("/api/devices", headers={"X-API-Key": key}).status_code == 401


@pytest.mark.parametrize(
    "path", ["/api/maintenance/cleanup", "/api/capture/start", "/api/capture/stop"]
)
def test_viewer_cannot_delete_data_or_control_capture(api_client, path):
    headers = {"X-API-Key": _api_key(api_client, UserRole.VIEWER)}
    assert api_client.post(path, headers=headers).status_code == 403


def test_operator_can_clean_up(api_client):
    headers = {"X-API-Key": _api_key(api_client, UserRole.OPERATOR)}
    assert api_client.post("/api/maintenance/cleanup", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "protocols", [None, [WS_PROTOCOL], [WS_PROTOCOL, f"{WS_TOKEN_PREFIX}not-a-token"]]
)
def test_websocket_refuses_before_accepting(api_client, protocols):
    with pytest.raises(WebSocketDisconnect) as refused:
        with api_client.websocket_connect("/ws", subprotocols=protocols):
            pass
    assert refused.value.code == 1008


def test_websocket_accepts_a_token(auth_client):
    token = auth_client.headers.pop("Authorization").removeprefix("Bearer ")
    protocols = [WS_PROTOCOL, WS_TOKEN_PREFIX + token]
    with auth_client.websocket_connect("/ws", subprotocols=protocols) as ws:
        # The answer names only the protocol: never send the token back.
        assert ws.accepted_subprotocol == WS_PROTOCOL
        assert ws.receive_json()["type"] == "initial_state"


def test_browser_can_read_the_refusal(api_client):
    """Without CORS headers on a 401, the website sees a network error, not a sign-in."""
    response = api_client.get("/api/devices", headers={"Origin": config.allowed_origins[0]})
    assert response.status_code == 401
    assert "access-control-allow-origin" in response.headers
