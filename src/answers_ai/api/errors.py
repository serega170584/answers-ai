import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from answers_ai.domain.errors import InvalidToken, LLMBadResponse, LLMUnavailable, TokenExpired

logger = logging.getLogger(__name__)

WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}

# Сообщения общие: адрес Ollama, имя модели и тексты исключений клиенту не отдаются.
MESSAGE_VALIDATION = "Некорректный запрос"
MESSAGE_LLM_UNAVAILABLE = "Модель временно недоступна, повторите запрос позже"
MESSAGE_LLM_BAD_RESPONSE = "Модель вернула некорректный ответ"
MESSAGE_INTERNAL = "Внутренняя ошибка сервиса"
# Сообщения аутентификации общие: причина отказа клиенту не раскрывается.
MESSAGE_MISSING_TOKEN = "Требуется заголовок Authorization: Bearer <token>"
MESSAGE_INVALID_TOKEN = "Недействительный токен"
MESSAGE_TOKEN_EXPIRED = "Срок действия токена истёк"


class ApiError(Exception):
    """Ошибка, которую формирует сам слой API (например, отсутствие токена)."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def error_body(code: str, message: str, details: list[dict[str, str]] | None = None) -> dict:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def _response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_body(code, message, details),
        headers=headers,
    )


def _field_name(loc: tuple) -> str:
    """Имя поля из `loc` pydantic без префикса источника (`body`, `query`)."""
    parts = loc[1:]
    if not parts or all(isinstance(part, int) for part in parts):
        return str(loc[0]) if loc else "body"
    return ".".join(str(part) for part in parts)


async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _response(exc.status_code, exc.code, exc.message, headers=exc.headers)


async def _handle_token_expired(request: Request, exc: TokenExpired) -> JSONResponse:
    # str(exc) содержит только имя класса и причину, сам токен в исключение не попадает
    logger.warning("Отказ в доступе: %s", exc)
    return _response(401, "token_expired", MESSAGE_TOKEN_EXPIRED, headers=WWW_AUTHENTICATE)


async def _handle_invalid_token(request: Request, exc: InvalidToken) -> JSONResponse:
    logger.warning("Отказ в доступе: %s", exc)
    return _response(401, "invalid_token", MESSAGE_INVALID_TOKEN, headers=WWW_AUTHENTICATE)


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Из ошибок берём только имя поля и описание. Поля input и ctx не возвращаем,
    # чтобы не отражать клиенту присланные им данные.
    details = [
        {"field": _field_name(tuple(error["loc"])), "message": str(error["msg"])}
        for error in exc.errors()
    ]
    return _response(422, "validation_error", MESSAGE_VALIDATION, details)


async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    try:
        message = HTTPStatus(exc.status_code).phrase
    except ValueError:
        message = "HTTP error"
    # exc.headers сохраняем: для 405 там заголовок Allow
    return _response(exc.status_code, "http_error", message, headers=exc.headers)


async def _handle_llm_unavailable(request: Request, exc: LLMUnavailable) -> JSONResponse:
    logger.warning("Модель недоступна: %s", exc)
    return _response(503, "llm_unavailable", MESSAGE_LLM_UNAVAILABLE)


async def _handle_llm_bad_response(request: Request, exc: LLMBadResponse) -> JSONResponse:
    logger.warning("Некорректный ответ модели: %s", exc)
    return _response(502, "llm_bad_response", MESSAGE_LLM_BAD_RESPONSE)


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Необработанная ошибка при обработке запроса")
    return _response(500, "internal_error", MESSAGE_INTERNAL)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(TokenExpired, _handle_token_expired)
    app.add_exception_handler(InvalidToken, _handle_invalid_token)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(LLMUnavailable, _handle_llm_unavailable)
    app.add_exception_handler(LLMBadResponse, _handle_llm_bad_response)
    app.add_exception_handler(Exception, _handle_unexpected)
