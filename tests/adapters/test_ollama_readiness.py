import httpx
import pytest

from answers_ai.adapters.ollama_readiness import OllamaReadiness
from answers_ai.domain.models import Readiness

MODELS_BODY = {
    "object": "list",
    "data": [
        {"id": "qwen2.5-coder:7b", "object": "model"},
        {"id": "llama3.2:latest", "object": "model"},
        {"id": "llama3.1:8b", "object": "model"},
    ],
}


def _readiness(handler, model="qwen2.5-coder:7b", base_url="http://ollama.test/v1", **kwargs):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OllamaReadiness(base_url=base_url, model=model, http_client=client, **kwargs)


def _json(body, status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return handler


def _raises(exc_factory):
    def handler(request: httpx.Request):
        raise exc_factory(request)

    return handler


async def test_ready_when_model_is_installed():
    assert await _readiness(_json(MODELS_BODY)).check() == Readiness(ready=True)


async def test_model_without_tag_matches_latest():
    assert await _readiness(_json(MODELS_BODY), model="llama3.2").check() == Readiness(ready=True)


async def test_model_without_tag_does_not_match_other_tags():
    # установлен только llama3.1:8b, а не llama3.1:latest
    result = await _readiness(_json(MODELS_BODY), model="llama3.1").check()

    assert result == Readiness(ready=False, reason="model_not_found")


async def test_not_ready_when_model_is_missing():
    result = await _readiness(_json(MODELS_BODY), model="mistral:7b").check()

    assert result == Readiness(ready=False, reason="model_not_found")


async def test_not_ready_when_model_list_is_empty():
    result = await _readiness(_json({"object": "list", "data": []})).check()

    assert result == Readiness(ready=False, reason="model_not_found")


@pytest.mark.parametrize(
    "handler",
    [
        _raises(lambda r: httpx.ConnectError("refused", request=r)),
        _raises(lambda r: httpx.ReadTimeout("timeout", request=r)),
        _raises(lambda r: httpx.ConnectTimeout("timeout", request=r)),
    ],
    ids=["connect-error", "read-timeout", "connect-timeout"],
)
async def test_unreachable_on_network_failure(handler):
    result = await _readiness(handler).check()

    assert result == Readiness(ready=False, reason="unreachable")


@pytest.mark.parametrize("status", [404, 500, 503])
async def test_bad_response_on_non_200_status(status):
    result = await _readiness(_json({"error": "x"}, status=status)).check()

    assert result == Readiness(ready=False, reason="bad_response")


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(200, content=b"not json"),
        _json({"object": "list"}),
        _json({"data": "oops"}),
        _json({"data": [{"object": "model"}]}),
        _json({"data": [None]}),
        _json([1, 2, 3]),
    ],
    ids=[
        "not-json",
        "no-data-field",
        "data-not-a-list",
        "item-without-id",
        "item-is-null",
        "root-is-list",
    ],
)
async def test_bad_response_on_unexpected_body(handler):
    result = await _readiness(handler).check()

    assert result == Readiness(ready=False, reason="bad_response")


async def test_requests_models_endpoint_without_double_slash():
    urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return httpx.Response(200, json=MODELS_BODY)

    await _readiness(handler, base_url="http://ollama.test/v1/").check()

    assert urls == ["http://ollama.test/v1/models"]


async def test_request_uses_configured_timeout():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.extensions["timeout"])
        return httpx.Response(200, json=MODELS_BODY)

    await _readiness(handler, timeout=2.5).check()

    assert seen == {"connect": 2.5, "read": 2.5, "write": 2.5, "pool": 2.5}


async def test_default_timeout_is_within_requirement_limit():
    # требование 2.4: проверка готовности не дольше 5 секунд
    assert OllamaReadiness("http://ollama.test/v1", "m")._timeout <= 5
