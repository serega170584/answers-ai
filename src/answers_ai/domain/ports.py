from typing import Protocol

from answers_ai.domain.models import Completion, Document, Message


class Retriever(Protocol):
    async def search(self, question: str) -> list[Document]: ...


class LLMClient(Protocol):
    async def complete(self, messages: list[Message]) -> Completion: ...
