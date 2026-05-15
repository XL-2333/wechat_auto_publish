from __future__ import annotations

import hmac
from typing import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


PUBLIC_PATH_PREFIXES: tuple[str, ...] = (
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
)


class APITokenAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, token: str | None) -> None:
        super().__init__(app)
        self._token = token or None

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if self._token is None:
            return await call_next(request)

        path = request.url.path
        if any(path == prefix or path.startswith(prefix + "/") or path == prefix for prefix in PUBLIC_PATH_PREFIXES):
            return await call_next(request)
        if path == "/":
            return await call_next(request)

        presented = self._extract_token(request)
        if presented is None or not hmac.compare_digest(presented, self._token):
            return JSONResponse(
                {"detail": "missing or invalid API token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    @staticmethod
    def _extract_token(request: Request) -> str | None:
        header_token = request.headers.get("X-API-Token")
        if header_token:
            return header_token.strip()
        auth = request.headers.get("Authorization")
        if auth and auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return None
