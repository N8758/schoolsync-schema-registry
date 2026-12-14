"""Application errors and RFC 7807 style response helpers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ApplicationError(Exception):
    """Safe, client-facing application error."""

    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        *,
        type_uri: str = "about:blank",
        instance: str | None = None,
        extensions: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        if not 400 <= status_code <= 599:
            raise ValueError("Application errors must use a 4xx or 5xx status")
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.type_uri = type_uri
        self.instance = instance
        self.extensions = extensions or {}


def problem_response(error: ApplicationError) -> JSONResponse:
    """Render a problem+json body without including internal exception data."""
    body: dict[str, Any] = {
        "type": error.type_uri,
        "title": error.title,
        "status": error.status_code,
        "detail": error.detail,
    }
    if error.instance is not None:
        body["instance"] = error.instance
    body.update(error.extensions)
    return JSONResponse(
        status_code=error.status_code,
        content=body,
        media_type="application/problem+json",
    )


async def application_error_handler(
    request: Request, error: ApplicationError
) -> JSONResponse:
    """FastAPI handler for known application errors."""
    if error.instance is None:
        error.instance = request.url.path
    return problem_response(error)


def register_exception_handlers(app: FastAPI) -> None:
    """Register the application's safe error handler on a FastAPI app."""
    app.add_exception_handler(ApplicationError, application_error_handler)
