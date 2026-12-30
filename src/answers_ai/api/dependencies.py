from typing import Annotated

from fastapi import Header, Request

from answers_ai.api.errors import ApiError
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.domain.ports import ReadinessCheck

MAX_USER_ID_LENGTH = 128


def get_user_id(x_user_id: Annotated[str | None, Header()] = None) -> str:
    user_id = (x_user_id or "").strip()
    # Langfuse принимает user_id только в US-ASCII, поэтому остальное отсекаем здесь.
    if not user_id or len(user_id) > MAX_USER_ID_LENGTH or not user_id.isascii():
        raise ApiError(
            status_code=400,
            code="invalid_user_id",
            message="Заголовок X-User-Id обязателен: до 128 символов, только ASCII",
        )
    return user_id


def get_answer_question(request: Request) -> AnswerQuestion:
    return request.app.state.answer_question


def get_readiness_check(request: Request) -> ReadinessCheck:
    return request.app.state.readiness
