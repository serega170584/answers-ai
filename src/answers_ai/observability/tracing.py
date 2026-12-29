"""Тонкая обёртка над Langfuse SDK.

Остальной код не импортирует langfuse напрямую. Любой сбой трейсинга здесь
перехватывается и пишется в лог, чтобы он не ломал обработку запроса.
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from typing import Any, TypeVar

from langfuse import Langfuse, get_client, observe, propagate_attributes

from answers_ai.config import Settings

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


def init_langfuse(settings: Settings) -> Langfuse:
    """Создаёт клиент Langfuse из настроек (а не из переменных окружения)."""
    return Langfuse(
        public_key=settings.langfuse_public_key.get_secret_value(),
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        host=settings.langfuse_host,
    )


def traced_root(name: str) -> Callable[[F], F]:
    """Декоратор: функция становится корневым спаном (трейсом)."""
    return observe(name=name)


def traced_span(name: str) -> Callable[[F], F]:
    """Декоратор: функция становится вложенным спаном поиска контекста."""
    return observe(name=name, as_type="retriever")


@contextmanager
def trace_context(
    *,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[None]:
    """Задаёт атрибуты трейса для всех спанов внутри блока.

    Ошибка Langfuse при входе в контекст не прерывает выполнение блока.
    """
    stack = ExitStack()
    try:
        stack.enter_context(propagate_attributes(user_id=user_id, tags=tags, metadata=metadata))
    except Exception:
        logger.warning("Не удалось задать атрибуты трейса", exc_info=True)
    try:
        yield
    finally:
        try:
            stack.close()
        except Exception:
            logger.warning("Не удалось закрыть контекст трейса", exc_info=True)


def current_trace_id() -> str | None:
    try:
        return get_client().get_current_trace_id()
    except Exception:
        logger.warning("Не удалось получить trace_id", exc_info=True)
        return None


def shutdown_langfuse(client: Langfuse | None = None) -> None:
    """Отправляет накопленные данные. Вызывается при остановке сервиса."""
    try:
        (client or get_client()).flush()
    except Exception:
        logger.warning("Не удалось отправить данные в Langfuse при остановке", exc_info=True)
