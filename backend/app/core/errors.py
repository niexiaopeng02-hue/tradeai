import logging
import re
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("tradeai.errors")


def error_payload(request: Request, code: str, message: str) -> dict:
    return {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", "unknown"),
    }


def code_from_detail(detail: object, status_code: int) -> str:
    if isinstance(detail, str):
        normalized = re.sub(r"[^A-Z0-9]+", "_", detail.upper()).strip("_")
        if normalized:
            return normalized[:80]
    return f"HTTP_{status_code}"


async def http_exception_handler(request: Request, exc: HTTPException):
    message = str(exc.detail) if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(request, code_from_detail(exc.detail, exc.status_code), message),
        headers=exc.headers,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            **error_payload(request, "REQUEST_VALIDATION_ERROR", "Request validation failed"),
            "errors": [
                {"field": ".".join(str(item) for item in error["loc"]), "message": error["msg"]}
                for error in exc.errors()
            ],
        },
    )


async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error(
        "Unhandled error request_id=%s type=%s",
        getattr(request.state, "request_id", "unknown"),
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content=error_payload(request, "INTERNAL_SERVER_ERROR", "An unexpected error occurred"),
    )
