from typing import Protocol

from answers_ai.domain.models import Completion, Document, Message, Principal, Readiness


class Retriever(Protocol):
    async def search(self, question: str) -> list[Document]: ...


class LLMClient(Protocol):
    async def complete(self, messages: list[Message]) -> Completion: ...


class ReadinessCheck(Protocol):
    async def check(self) -> Readiness: ...


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Principal:
        """Проверяет токен и возвращает пользователя.

        Выбрасывает `TokenExpired` или `InvalidToken`.
        """
        ...


class FeedbackSink(Protocol):
    def record(self, trace_id: str, user_id: str, helpful: bool, comment: str | None) -> None:
        """Сохраняет оценку ответа.

        Не должен бросать исключения: сбой хранилища не ломает запрос.
        """
        ...
