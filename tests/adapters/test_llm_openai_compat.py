import json

import httpx
import openai
import pytest

from answers_ai.adapters.llm_openai_compat import TEMPERATURE, OpenAICompatLLM
from answers_ai.domain.errors import LLMBadResponse, LLMUnavailable
from answers_ai.domain.models import Message

MESSAGES = [
    Message(role="system", content="инструкция"),
    Message(role="user", content="вопрос"),
]


def _completion_payload(content: str | None = "ответ") -> dict:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1,
        "model": "llama3.2",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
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


def _status(code: int, body: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json=body or {"error": {"message": "boom"}})

    return handler


def _raises(exc_factory):
    def handler(request: httpx.Request):
        raise exc_factory(request)

    return handler


def _respond(**kwargs):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, **kwargs)

    return handler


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


@pytest.mark.parametrize(
    ("handler", "reason", "cause"),
    [
        (
            _raises(lambda r: httpx.ConnectError("refused", request=r)),
            "connection_error",
            openai.APIConnectionError,
        ),
        (
            _raises(lambda r: httpx.ReadTimeout("timeout", request=r)),
            "timeout",
            openai.APITimeoutError,
        ),
        (
            _status(404, {"error": {"message": "model not found"}}),
            "model_not_found",
            openai.NotFoundError,
        ),
        (_status(500), "http_5xx", openai.InternalServerError),
        (_status(503), "http_5xx", openai.APIStatusError),
    ],
    ids=["connect-error", "timeout", "http-404", "http-500", "http-503"],
)
async def test_unavailable_model_raises_llm_unavailable(handler, reason, cause):
    with pytest.raises(LLMUnavailable) as exc_info:
        await _llm(handler).complete(MESSAGES)

    assert exc_info.value.reason == reason
    assert isinstance(exc_info.value.__cause__, cause)


@pytest.mark.parametrize(
    ("handler", "reason"),
    [
        (_status(400), "http_4xx"),
        (_status(429), "http_4xx"),
        (_respond(text="not json", headers={"content-type": "text/plain"}), "invalid_response"),
        (
            _respond(content=b"not json", headers={"content-type": "application/json"}),
            "invalid_response",
        ),
        (_respond(json={}), "no_choices"),
        (_respond(json={**_completion_payload(), "choices": []}), "no_choices"),
        (
            _respond(json={**_completion_payload(), "choices": [{"index": 0}]}),
            "invalid_response",
        ),
        (_respond(json=_completion_payload(None)), "empty_completion"),
        (_respond(json=_completion_payload("")), "empty_completion"),
        (_respond(json=_completion_payload("  \n\t ")), "empty_completion"),
    ],
    ids=[
        "http-400",
        "http-429",
        "body-text-plain",
        "body-invalid-json",
        "no-choices-field",
        "empty-choices",
        "choice-without-message",
        "content-null",
        "content-empty",
        "content-whitespace",
    ],
)
async def test_unusable_response_raises_llm_bad_response(handler, reason):
    with pytest.raises(LLMBadResponse) as exc_info:
        await _llm(handler).complete(MESSAGES)

    assert exc_info.value.reason == reason


async def test_does_not_retry_on_failure():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500, json={"error": {"message": "boom"}})

    with pytest.raises(LLMUnavailable):
        await _llm(handler).complete(MESSAGES)

    assert calls == 1


async def test_unrelated_errors_are_not_converted():
    class Boom(Exception):
        pass

    def handler(request: httpx.Request):
        raise Boom("not an http problem")

    with pytest.raises(Exception) as exc_info:  # noqa: B017
        await _llm(handler).complete(MESSAGES)

    assert not isinstance(exc_info.value, (LLMUnavailable, LLMBadResponse))
