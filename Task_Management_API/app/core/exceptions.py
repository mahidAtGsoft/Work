"""Domain exceptions and the FastAPI handlers that turn them into one JSON shape.

Every error response looks like::

    {"error": {"code": "not_found", "message": "...", "details": {...} | [...] | null}}
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """Base class for errors the API raises on purpose."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"

    def __init__(self, resource: str, identifier: object) -> None:
        super().__init__(
            f"{resource} {identifier} not found",
            details={"resource": resource, "id": identifier},
        )


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class VersionConflictError(ConflictError):
    """Optimistic-lock failure: the client edited a stale copy of the task."""

    code = "version_conflict"

    def __init__(self, *, expected: int, current: int) -> None:
        super().__init__(
            "Task was modified by someone else; reload it and retry",
            details={"expected_version": expected, "current_version": current},
        )


class BusinessRuleError(AppError):
    """Request is well-formed but violates a domain rule (HTTP 422)."""

    status_code = 422
    code = "business_rule_violation"


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


def _response(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(error_body(code, message, details)),
    )


# PostgreSQL SQLSTATE -> (HTTP status, error code, message)
_INTEGRITY_MAP: dict[str, tuple[int, str, str]] = {
    "23505": (409, "unique_violation", "A resource with these unique values already exists"),
    "23503": (409, "foreign_key_violation", "Referenced resource is missing or still in use"),
    "23514": (422, "check_violation", "A value violates a database constraint"),
    "23502": (422, "not_null_violation", "A required value is missing"),
}


def _sqlstate(exc: IntegrityError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return _response(exc.status_code, exc.code, exc.message, exc.details)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": list(e["loc"]), "message": e["msg"], "type": e["type"]} for e in exc.errors()
    ]
    return _response(422, "validation_error", "Request validation failed", details)


async def integrity_error_handler(_: Request, exc: IntegrityError) -> JSONResponse:
    status, code, message = _INTEGRITY_MAP.get(
        _sqlstate(exc) or "", (409, "integrity_error", "Database integrity error")
    )
    # SQLAlchemy wraps the driver error; asyncpg's original (with the constraint name) is __cause__.
    driver_exc = getattr(exc.orig, "__cause__", None) or exc.orig
    constraint = getattr(driver_exc, "constraint_name", None)
    return _response(status, code, message, {"constraint": constraint} if constraint else None)


async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return _response(exc.status_code, code, str(exc.detail))


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(IntegrityError, integrity_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
