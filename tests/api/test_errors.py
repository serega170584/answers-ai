import logging

import pytest
from fastapi.testclient import TestClient

from answers_ai.api.dependencies import get_answer_question
from answers_ai.api.errors import (
    MESSAGE_INTERNAL,
    MESSAGE_LLM_BAD_RESPONSE,
    MESSAGE_LLM_UNAVAILABLE,
    error_body,
)
from answers_ai.domain.errors import LLMBadResponse, LLMUnavailable
from answers_ai.domain.models import Answer
from answers_ai.main import app

HEADERS = {"X-User-Id": "user-1"}
QUESTION = {"question": "Сколько идёт доставка?"}


class RaisingUseCase:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def execute(self, question: str, user_id: str):
        raise self._error


class OkUseCase:
    async def execute(self, question: str, user_id: str) -> Answer:
        return Answer(text="ok", trace_id=None, context_found=False)


@pytest.fixture
def make_client():
    def factory(error: Exception | None = None) -> TestClient:
        # lifespan в тестах не запускается, поэтому зависимость подменяем всегда
        use_case = RaisingUseCase(error) if error is not None else OkUseCase()
        app.dependency_overrides[get_answer_question] = lambda: use_case
        # без raise_server_exceptions=False TestClient перебросил бы исключение вместо ответа
        return TestClient(app, raise_server_exceptions=False)

    yield factory
    app.dependency_overrides.clear()


def test_error_body_without_details_has_no_details_key():
    assert error_body("code", "message") == {"error": {"code": "code", "message": "message"}}


def test_error_body_with_details():
    body = error_body("c", "m", [{"field": "question", "message": "bad"}])

    assert body["error"]["details"] == [{"field": "question", "message": "bad"}]


def test_llm_unavailable_returns_503(make_client):
    client = make_client(LLMUnavailable("timeout"))

    response = client.post("/v1/answer", json=QUESTION, headers=HEADERS)

    assert response.status_code == 503
    assert response.json() == {
        "error": {"code": "llm_unavailable", "message": MESSAGE_LLM_UNAVAILABLE}
    }


def test_llm_bad_response_returns_502(make_client):
    client = make_client(LLMBadResponse("empty_completion"))

    response = client.post("/v1/answer", json=QUESTION, headers=HEADERS)

    assert response.status_code == 502
    assert response.json() == {
        "error": {"code": "llm_bad_response", "message": MESSAGE_LLM_BAD_RESPONSE}
    }


def test_unexpected_error_returns_500(make_client):
    client = make_client(RuntimeError("boom"))

    response = client.post("/v1/answer", json=QUESTION, headers=HEADERS)

    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error", "message": MESSAGE_INTERNAL}}


@pytest.mark.parametrize(
    "error",
    [
        LLMUnavailable("timeout"),
        LLMBadResponse("empty_completion"),
        RuntimeError("connect to http://localhost:11434 failed for model qwen2.5-coder:7b"),
    ],
    ids=["503", "502", "500"],
)
def test_error_bodies_do_not_leak_internals(make_client, error):
    response = make_client(error).post("/v1/answer", json=QUESTION, headers=HEADERS)

    text = response.text
    for secret in ("11434", "localhost", "qwen", "Traceback", "timeout", "empty_completion"):
        assert secret not in text
    assert "reason" not in text


def test_llm_error_is_logged_with_reason(make_client, caplog):
    client = make_client(LLMUnavailable("timeout"))

    with caplog.at_level(logging.WARNING, logger="answers_ai.api.errors"):
        client.post("/v1/answer", json=QUESTION, headers=HEADERS)

    assert "LLMUnavailable: timeout" in caplog.text


def test_unexpected_error_is_logged_with_traceback(make_client, caplog):
    client = make_client(RuntimeError("boom"))

    with caplog.at_level(logging.ERROR, logger="answers_ai.api.errors"):
        client.post("/v1/answer", json=QUESTION, headers=HEADERS)

    record = next(r for r in caplog.records if r.name == "answers_ai.api.errors")
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert "boom" in caplog.text


def test_validation_details_contain_field_and_message_only(make_client):
    client = make_client()
    secret_question = "x" * 1001

    response = client.post("/v1/answer", json={"question": secret_question}, headers=HEADERS)

    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert len(details) == 1
    assert set(details[0]) == {"field", "message"}
    assert details[0]["field"] == "question"
    assert "x" * 50 not in response.text  # значение, присланное клиентом, не возвращается


def test_malformed_json_body_returns_validation_error(make_client):
    client = make_client()

    response = client.post(
        "/v1/answer",
        content="{not json",
        headers={**HEADERS, "Content-Type": "application/json"},
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "body"


def test_missing_body_returns_validation_error(make_client):
    response = make_client().post("/v1/answer", headers=HEADERS)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unknown_path_returns_404_in_unified_format(make_client):
    response = make_client().get("/no-such-path")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "http_error", "message": "Not Found"}}


def test_wrong_method_returns_405_with_allow_header(make_client):
    response = make_client().get("/v1/answer")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "http_error"
    assert response.json()["error"]["message"] == "Method Not Allowed"
    assert "POST" in response.headers["allow"]
