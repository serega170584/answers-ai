from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    title: str
    text: str
    keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Message:
    role: Literal["system", "user"]
    content: str


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    model: str


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    trace_id: str | None
    context_found: bool


@dataclass(frozen=True, slots=True)
class Readiness:
    ready: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Principal:
    """Проверенный пользователь. Сейчас только идентификатор, позже сюда могут добавиться роли."""

    user_id: str
