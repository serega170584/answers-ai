"""Сквозная проверка маскирования. Запускается отдельным процессом из тестов.

Клиент Langfuse регистрируется в процессе глобально, поэтому в основном процессе тестов его
создавать нельзя: он влиял бы на остальные тесты. Здесь используются настоящие `AnswerQuestion`,
`OpenAICompatLLM` и `init_langfuse`, а сеть заменена: спаны собирает встроенный экспортёр,
HTTP-запросы SDK и запросы к модели записываются подменённым транспортом.

Аргумент: JSON с полями mode ("normal", "broken" или "unmasked"), question, user_id, reply.
Результат: одна строка `RESULT:{...}` в стандартном выводе.
"""

import asyncio
import functools
import json
import os
import sys

# Тесты отключают трейсинг переменной окружения. Здесь он нужен включённым.
for _name in list(os.environ):
    if _name.startswith("LANGFUSE_"):
        del os.environ[_name]

import httpx  # noqa: E402
from langfuse import Langfuse  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)

from answers_ai.adapters.llm_openai_compat import OpenAICompatLLM  # noqa: E402
from answers_ai.adapters.retriever_memory import InMemoryRetriever  # noqa: E402
from answers_ai.application.answer_question import AnswerQuestion  # noqa: E402
from answers_ai.config import Settings  # noqa: E402
from answers_ai.observability import masking, tracing  # noqa: E402


def main(payload: dict) -> dict:
    if payload["mode"] == "unmasked":
        # контрольный прогон: без маскирования исходные данные обязаны попасть в Langfuse,
        # иначе проверки утечек в тестах ничего не доказывают
        tracing.mask_data = lambda *, data, **kwargs: data
        tracing.safe_mask_text = lambda text: text

    if payload["mode"] == "broken":
        # сбой правил маскирования: ни одно исходное значение не должно уйти в Langfuse
        def broken(text):
            raise RuntimeError("masking is broken")

        masking.mask_text = broken

    exporter = InMemorySpanExporter()
    http_requests: list[dict] = []

    def langfuse_http(request: httpx.Request) -> httpx.Response:
        http_requests.append({"url": str(request.url), "body": request.content.decode("utf-8")})
        return httpx.Response(207, json={"successes": [], "errors": []})

    # init_langfuse создаёт клиент сам, поэтому подставляем экспортёр и транспорт через класс
    tracing.Langfuse = functools.partial(
        Langfuse,
        span_exporter=exporter,
        httpx_client=httpx.Client(transport=httpx.MockTransport(langfuse_http)),
    )
    settings = Settings(
        _env_file=None,
        langfuse_host="http://langfuse.test",
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
        ollama_url="http://ollama.test/v1",
        model="test-model",
    )
    client = tracing.init_langfuse(settings)

    model_requests: list[dict] = []

    def ollama(request: httpx.Request) -> httpx.Response:
        model_requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "created": 1,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": payload["reply"]},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    llm = OpenAICompatLLM(
        "http://ollama.test/v1",
        "test-model",
        5,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(ollama)),
    )
    use_case = AnswerQuestion(InMemoryRetriever(), llm)

    answer = asyncio.run(use_case.execute(payload["question"], payload["user_id"]))
    client.flush()

    return {
        "answer_text": answer.text,
        "context_found": answer.context_found,
        "model_requests": model_requests,
        "spans": [
            {"name": span.name, "attributes": {k: str(v) for k, v in span.attributes.items()}}
            for span in exporter.get_finished_spans()
        ],
        "http_requests": http_requests,
    }


if __name__ == "__main__":
    result = main(json.loads(sys.argv[1]))
    print("RESULT:" + json.dumps(result, ensure_ascii=False))
