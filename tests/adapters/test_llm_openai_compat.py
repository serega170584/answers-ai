import json

import httpx
import pytest

from answers_ai.adapters.llm_openai_compat import TEMPERATURE, OpenAICompatLLM
from answers_ai.domain.models import Message

MESSAGES = [
    Message(role="system", content="инструкция"),
    Message(role="user", content="вопрос"),
]


def _completion_payload(text: str = "ответ") -> dict:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1,
        "model": "llama3.2",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
    }


def _llm(handler) -> OpenAICompatLLM:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatLLM(
        base_url="http://ollama.test/v1", model="llama3.2", timeout=5, http_client=client
    )


async def test_sends_expected_request_and_returns_completion():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion_payload("Доставка 2-5 дней"))

    completion = await _llm(handler).complete(MESSAGES)

    assert captured["url"] == "http://ollama.test/v1/chat/completions"
    assert captured["body"]["model"] == "llama3.2"
    assert captured["body"]["temperature"] == TEMPERATURE == 0.2
    assert captured["body"]["messages"] == [
        {"role": "system", "content": "инструкция"},
        {"role": "user", "content": "вопрос"},
    ]
    assert completion.text == "Доставка 2-5 дней"
    assert completion.model == "llama3.2"


async def test_http_error_is_propagated():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "boom"}})

    with pytest.raises(Exception):  # noqa: B017 - типизированные ошибки появятся на этапе 2
        await _llm(handler).complete(MESSAGES)


async def test_does_not_retry_on_failure():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500, json={"error": {"message": "boom"}})

    with pytest.raises(Exception):  # noqa: B017
        await _llm(handler).complete(MESSAGES)

    assert calls == 1


async def test_timeout_is_propagated_as_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(Exception):  # noqa: B017
        await _llm(handler).complete(MESSAGES)
