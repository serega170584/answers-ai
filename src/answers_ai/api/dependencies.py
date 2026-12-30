from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from answers_ai.api.errors import MESSAGE_MISSING_TOKEN, WWW_AUTHENTICATE, ApiError
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.application.submit_feedback import SubmitFeedback
from answers_ai.domain.ports import ReadinessCheck, TokenVerifier

# auto_error=False: отсутствие токена обрабатываем сами, в едином формате ошибок.
# Схема также добавляет в /docs кнопку Authorize.
bearer_scheme = HTTPBearer(auto_error=False)


def get_token_verifier(request: Request) -> TokenVerifier:
    return request.app.state.token_verifier


def get_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
) -> str:
    """Пользователь определяется только проверенным токеном (поле `sub`)."""
    if credentials is None:
        raise ApiError(
            status_code=401,
            code="missing_token",
            message=MESSAGE_MISSING_TOKEN,
            headers=WWW_AUTHENTICATE,
        )
    return verifier.verify(credentials.credentials).user_id


def get_answer_question(request: Request) -> AnswerQuestion:
    return request.app.state.answer_question


def get_readiness_check(request: Request) -> ReadinessCheck:
    return request.app.state.readiness


def get_submit_feedback(request: Request) -> SubmitFeedback:
    return request.app.state.submit_feedback
