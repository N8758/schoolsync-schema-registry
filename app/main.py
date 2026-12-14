from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import (
    builds_router,
    jobs_router,
    joins_router,
    rejected_router,
    rows_router,
    suggestions_router,
    versions_router,
)
from app.core.exceptions import ApplicationError, application_error_handler

logger = logging.getLogger("schoolsync")


def create_app() -> FastAPI:
    application = FastAPI(title="SchoolSync API", version="1.0.0")
    application.include_router(suggestions_router)
    application.include_router(versions_router)
    application.include_router(builds_router)
    application.include_router(jobs_router)
    application.include_router(joins_router)
    application.include_router(rows_router)
    application.include_router(rejected_router)
    application.add_exception_handler(ApplicationError, application_error_handler)

    @application.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, error: RequestValidationError) -> JSONResponse:
        errors: list[dict[str, Any]] = [
            {
                "location": [str(part) for part in item.get("loc", ())],
                "message": item.get("msg", "Invalid value"),
                "code": item.get("type", "value_error"),
            }
            for item in error.errors()
        ]
        return JSONResponse(
            status_code=422,
            media_type="application/problem+json",
            content={
                "type": "urn:schoolsync:problem:validation_error",
                "title": "Request validation failed",
                "status": 422,
                "detail": "One or more request fields are invalid.",
                "errors": errors,
            },
        )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, error: HTTPException) -> JSONResponse:
        title = {404: "Not found", 405: "Method not allowed"}.get(error.status_code, "Request failed")
        return JSONResponse(
            status_code=error.status_code,
            media_type="application/problem+json",
            content={
                "type": f"urn:schoolsync:problem:http_{error.status_code}",
                "title": title,
                "status": error.status_code,
                "detail": "The requested resource or operation was not found."
                if error.status_code == 404
                else "The request could not be completed.",
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, error: Exception) -> JSONResponse:
        logger.error("Unhandled request failure")
        return JSONResponse(
            status_code=500,
            media_type="application/problem+json",
            content={
                "type": "urn:schoolsync:problem:internal_error",
                "title": "Internal server error",
                "status": 500,
                "detail": "The request could not be completed.",
            },
        )

    return application


app = create_app()
