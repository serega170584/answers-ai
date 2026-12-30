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
from answers_ai.observability.masking import FAILED_LABEL, mask_data, safe_mask_text

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


def init_langfuse(settings: Settings) -> Langfuse:
    """Создаёт клиент Langfuse из настроек (а не из переменных окружения).

    Параметр `mask` закрывает вход, выход и метаданные спанов. Идентификатор пользователя и
    метаданные трейса задаются отдельно (`propagate_attributes`), и их маскирует `trace_context`.
    """
    return Langfuse(
        public_key=settings.langfuse_public_key.get_secret_value(),
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        host=settings.langfuse_host,
        mask=mask_data,
    )


def traced_root(name: str) -> Callable[[F], F]:
    """Декоратор: функция становится корневым спаном (трейсом)."""
    return observe(name=name)


def traced_span(name: str) -> Callable[[F], F]:
    """Декоратор: функция становится вложенным спаном поиска контекста."""
    return observe(name=name, as_type="retriever")


def _mask_attributes(
    user_id: str | None, metadata: dict[str, Any] | None
) -> tuple[str | None, dict[str, Any] | None]:
    """Маскирует атрибуты трейса, которые Langfuse сам не маскирует. Исключений не бросает."""
    masked_user_id = None if user_id is None else safe_mask_text(user_id)
    if metadata is None:
        return masked_user_id, None
    try:
        return masked_user_id, mask_data(data=metadata)
    except Exception as exc:  # noqa: BLE001 - защитный перехват, значения в лог не пишем
        logger.error("Не удалось замаскировать метаданные трейса: %s", type(exc).__name__)
        return masked_user_id, {key: FAILED_LABEL for key in metadata}


@contextmanager
def trace_context(
    *,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[None]:
    """Задаёт атрибуты трейса для всех спанов внутри блока.

    Ошибка Langfuse при входе в контекст не прерывает выполнение блока. В Langfuse уходит
    замаскированный `user_id` и замаскированные метаданные, а вызывающий код передаёт настоящие.
    """
    masked_user_id, masked_metadata = _mask_attributes(user_id, metadata)
    stack = ExitStack()
    try:
        stack.enter_context(
            propagate_attributes(user_id=masked_user_id, tags=tags, metadata=masked_metadata)
        )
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
