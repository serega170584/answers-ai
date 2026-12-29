from typing import Annotated

from fastapi import Header, HTTPException, Request

from answers_ai.application.answer_question import AnswerQuestion

MAX_USER_ID_LENGTH = 128


def get_user_id(x_user_id: Annotated[str | None, Header()] = None) -> str:
    user_id = (x_user_id or "").strip()
    # Langfuse принимает user_id только в US-ASCII, поэтому остальное отсекаем здесь.
    if not user_id or len(user_id) > MAX_USER_ID_LENGTH or not user_id.isascii():
        raise HTTPException(
            status_code=400,
            detail="Заголовок X-User-Id обязателен: до 128 символов, только ASCII",
        )
    return user_id


def get_answer_question(request: Request) -> AnswerQuestion:
    return request.app.state.answer_question
