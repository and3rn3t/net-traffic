"""
FastAPI authentication dependencies
Provides dependency injection for authentication and authorization
"""

from fastapi import Depends, Header, HTTPException, WebSocketException, status
from fastapi.security import OAuth2PasswordBearer
from starlette.requests import HTTPConnection

from models.auth import User, UserRole
from services.auth_service import AuthService
from utils.constants import ErrorMessages

# Security schemes
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login", auto_error=False)

# The only paths that answer without a login. A new route is closed until it is named here.
OPEN_PATHS = frozenset({"/", "/api/health", "/api/auth/login"})

# A browser opens `/ws` with the subprotocols [WS_PROTOCOL, WS_TOKEN_PREFIX + <JWT>].
WS_PROTOCOL = "netinsight"
WS_TOKEN_PREFIX = "bearer."

# Global auth service instance (will be initialized in main.py)
auth_service: AuthService | None = None


def set_auth_service(service: AuthService):
    """Set global auth service instance"""
    global auth_service
    auth_service = service


async def authenticate(token: str | None, api_key: str | None) -> User | None:
    """Return the enabled user behind a JWT or an API key, or None. The JWT is tried first."""
    if not auth_service:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service not available",
        )

    if token:
        token_data = auth_service.decode_access_token(token)
        if token_data and token_data.username:
            user = await auth_service.get_user_without_password(token_data.username)
            if user and not user.disabled:
                return user

    if api_key:
        user = await auth_service.verify_api_key(api_key)
        if user and not user.disabled:
            return user

    return None


def _websocket_token(connection: HTTPConnection) -> str | None:
    """Browsers can't set headers on a WebSocket, so the token travels as a subprotocol.

    Not in the URL: URLs end up in access logs.
    """
    for protocol in connection.scope.get("subprotocols", []):
        if protocol.startswith(WS_TOKEN_PREFIX):
            return protocol.removeprefix(WS_TOKEN_PREFIX)
    return None


async def require_login(connection: HTTPConnection) -> None:
    """App-wide dependency: every route and WebSocket needs a login, except OPEN_PATHS."""
    if connection.scope["path"] in OPEN_PATHS:
        return

    scheme, _, credentials = connection.headers.get("Authorization", "").partition(" ")
    token = credentials if scheme.lower() == "bearer" else None
    api_key = connection.headers.get("X-API-Key")

    if connection.scope["type"] == "websocket":
        if not await authenticate(token or _websocket_token(connection), api_key):
            raise WebSocketException(
                code=status.WS_1008_POLICY_VIOLATION, reason=ErrorMessages.UNAUTHORIZED
            )
        return

    if not await authenticate(token, api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=ErrorMessages.UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    x_api_key: str | None = Header(None),
) -> User:
    """Get the current user from a JWT or an API key, or refuse with 401."""
    user = await authenticate(token, x_api_key)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=ErrorMessages.UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """
    Get current active user (not disabled)
    """
    if current_user.disabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled"
        )
    return current_user


def require_role(allowed_roles: list[UserRole]):
    """
    Dependency factory for role-based access control
    Returns a dependency that checks if user has required role

    Usage:
        @app.get("/admin", dependencies=[Depends(require_role([UserRole.ADMIN]))])
    """

    async def check_role(current_user: User = Depends(get_current_active_user)):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=ErrorMessages.FORBIDDEN
            )
        return current_user

    return check_role


# Convenience dependencies for common role requirements
async def require_admin(current_user: User = Depends(get_current_active_user)) -> User:
    """Require admin role"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ErrorMessages.FORBIDDEN)
    return current_user


async def require_operator_or_admin(current_user: User = Depends(get_current_active_user)) -> User:
    """Require operator or admin role"""
    if current_user.role not in [UserRole.OPERATOR, UserRole.ADMIN]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ErrorMessages.FORBIDDEN)
    return current_user


# Optional authentication (for endpoints that work with or without auth)
async def get_current_user_optional(
    token: str | None = Depends(oauth2_scheme),
    x_api_key: str | None = Header(None),
) -> User | None:
    """Get the current user if authenticated, None otherwise."""
    return await authenticate(token, x_api_key)
