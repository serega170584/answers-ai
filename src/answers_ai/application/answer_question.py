from answers_ai.domain.models import Answer, Document
from answers_ai.domain.ports import LLMClient, Retriever
from answers_ai.domain.prompts import build_messages
from answers_ai.observability.tracing import (
    current_trace_id,
    trace_context,
    traced_root,
    traced_span,
)

TRACE_TAGS = ["faq", "local-llama"]


class AnswerQuestion:
    def __init__(self, retriever: Retriever, llm: LLMClient) -> None:
        self._retriever = retriever
        self._llm = llm

    @traced_root("answer")
    async def execute(self, question: str, user_id: str) -> Answer:
        with trace_context(user_id=user_id, tags=TRACE_TAGS):
            documents = await self._retrieve(question)
            context_found = bool(documents)
            messages = build_messages(question, documents)

            with trace_context(metadata={"context_found": context_found}):
                completion = await self._llm.complete(messages)

            return Answer(
                text=completion.text,
                trace_id=current_trace_id(),
                context_found=context_found,
            )

    @traced_span("retrieve")
    async def _retrieve(self, question: str) -> list[Document]:
        return await self._retriever.search(question)
