"""Единый формат HTTP-ошибок на основе RFC 9457."""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.errors import ConflictError, DomainError, ForbiddenError, NotFoundError

PROBLEM_MEDIA_TYPE = "application/problem+json"
logger = logging.getLogger(__name__)


class Problem(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    instance: str


_DESCRIPTIONS = {
    400: "Некорректный формат запроса",
    403: "Операция недоступна указанному участнику",
    404: "Ресурс или сотрудник не найден",
    409: "Конфликт с текущим состоянием ресурса",
    422: "Нарушение ограничений входных данных или правил предметной области",
    500: "Внутренняя ошибка сервера",
}


def problem_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {
        code: {
            "description": _DESCRIPTIONS[code],
            "content": {PROBLEM_MEDIA_TYPE: {"schema": Problem.model_json_schema()}},
        }
        for code in codes
    }


def problem(
    request: Request,
    code: int,
    detail: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    document = Problem(
        type="about:blank",
        title=HTTPStatus(code).phrase,
        status=code,
        detail=detail,
        instance=request.url.path,
    )
    return JSONResponse(
        document.model_dump(mode="json"),
        status_code=code,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def domain_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DomainError):
        raise exc
    if isinstance(exc, NotFoundError):
        code = 404
    elif isinstance(exc, ForbiddenError):
        code = 403
    elif isinstance(exc, ConflictError):
        code = 409
    else:
        code = 422
    return problem(request, code, str(exc))


def validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = exc.errors()
    if any(error.get("type") == "json_invalid" for error in errors):
        return problem(request, 400, "Тело запроса содержит некорректный JSON")
    detail = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in errors[:5]
    )
    return problem(request, 422, detail or "Некорректные данные запроса")


def http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    detail = exc.detail if isinstance(exc.detail, str) else "HTTP-ошибка"
    return problem(request, exc.status_code, detail, headers=exc.headers)


def internal_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Внутренняя ошибка API", exc_info=exc)
    return problem(request, 500, "Не удалось обработать запрос")


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(Exception, internal_error)
