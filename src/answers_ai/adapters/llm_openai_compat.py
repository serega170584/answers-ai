import httpx
import openai
from langfuse.openai import AsyncOpenAI

from answers_ai.domain.errors import LLMBadResponse, LLMUnavailable
from answers_ai.domain.models import Completion, Message

TEMPERATURE = 0.2
GENERATION_NAME = "faq-answer"

# Клиент openai и обёртка Langfuse не проверяют структуру ответа строго. На нечитаемом теле
# (не JSON, нет message и т.п.) они выбрасывают обычные встроенные исключения.
_MALFORMED_RESPONSE_ERRORS = (ValueError, TypeError, AttributeError, IndexError, KeyError)


class OpenAICompatLLM:
    """Клиент OpenAI-совместимого API (Ollama). Вызов попадает в Langfuse как generation.

    Ошибки клиента преобразуются в доменные: `LLMUnavailable` и `LLMBadResponse`.
    """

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
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": m.role, "content": m.content} for m in messages],
                temperature=TEMPERATURE,
                name=GENERATION_NAME,
            )
            text = _extract_text(response)
        # Порядок важен: подкласс должен идти раньше родителя.
        except openai.APITimeoutError as exc:
            raise LLMUnavailable("timeout") from exc
        except openai.APIConnectionError as exc:
            raise LLMUnavailable("connection_error") from exc
        except openai.NotFoundError as exc:
            raise LLMUnavailable("model_not_found") from exc
        except openai.APIStatusError as exc:
            if exc.status_code >= 500:
                raise LLMUnavailable("http_5xx") from exc
            raise LLMBadResponse("http_4xx") from exc
        except openai.APIResponseValidationError as exc:
            raise LLMBadResponse("invalid_response") from exc
        except _MALFORMED_RESPONSE_ERRORS as exc:
            raise LLMBadResponse("invalid_response") from exc

        return Completion(text=text, model=response.model or self._model)


def _extract_text(response) -> str:
    if not response.choices:
        raise LLMBadResponse("no_choices")
    content = response.choices[0].message.content
    if content is None or not content.strip():
        raise LLMBadResponse("empty_completion")
    return content
