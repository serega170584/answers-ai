import httpx
from langfuse.openai import AsyncOpenAI

from answers_ai.domain.models import Completion, Message

TEMPERATURE = 0.2
GENERATION_NAME = "faq-answer"


class OpenAICompatLLM:
    """Клиент OpenAI-совместимого API (Ollama). Вызов попадает в Langfuse как generation."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._model = model
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key="ollama",  # Ollama ключ не проверяет, но клиенту нужно непустое значение
            timeout=timeout,
            max_retries=0,
            http_client=http_client,
        )

    async def complete(self, messages: list[Message]) -> Completion:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=TEMPERATURE,
            name=GENERATION_NAME,
        )
        text = response.choices[0].message.content or ""
        return Completion(text=text, model=response.model or self._model)
