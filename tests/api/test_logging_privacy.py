"""Проверка, что тексты пользователя и модели не попадают в логи сервиса."""

import logging

import pytest
from fastapi.testclient import TestClient

from answers_ai.adapters.retriever_memory import InMemoryRetriever
from answers_ai.api.dependencies import get_answer_question
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.domain.errors import LLMBadResponse, LLMUnavailable
from answers_ai.domain.models import Completion
from answers_ai.main import app

SECRET_QUESTION = (
    "Сколько идёт доставка? Мой email secret.person@example.com, карта 4111111111111111"
)
SECRET_REPLY = "Ответ модели с адресом hidden.reply@example.org и номером +998 90 123 45 67"
SECRETS = ["secret.person", "4111111111111111", "hidden.reply", "998 90 123 45 67", "Сколько идёт"]


class FakeLLM:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    async def complete(self, messages):
        if self._error:
            raise self._error
        return Completion(text=SECRET_REPLY, model="fake")


def client_with(llm) -> TestClient:
    use_case = AnswerQuestion(InMemoryRetriever(), llm)
    app.dependency_overrides[get_answer_question] = lambda: use_case
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    app.dependency_overrides.pop(get_answer_question, None)


def assert_no_secrets(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text, f"в логе оказалось: {secret}"


@pytest.mark.parametrize(
    "llm",
    [
        FakeLLM(),
        FakeLLM(error=LLMUnavailable("timeout")),
        FakeLLM(error=LLMBadResponse("empty_completion")),
        FakeLLM(error=RuntimeError("сбой внутри модели")),
    ],
    ids=["success", "unavailable", "bad-response", "unexpected"],
)
def test_logs_do_not_contain_question_or_answer(llm, auth_headers, caplog):
    client = client_with(llm)

    with caplog.at_level(logging.DEBUG):
        client.post("/v1/answer", json={"question": SECRET_QUESTION}, headers=auth_headers)

    assert_no_secrets(caplog.text)


def test_logs_do_not_contain_question_when_validation_fails(auth_headers, caplog):
    client = client_with(FakeLLM())

    with caplog.at_level(logging.DEBUG):
        client.post("/v1/answer", json={"question": SECRET_QUESTION * 20}, headers=auth_headers)

    assert_no_secrets(caplog.text)


def test_logs_do_not_contain_question_when_authentication_fails(caplog):
    client = client_with(FakeLLM())

    with caplog.at_level(logging.DEBUG):
        client.post(
            "/v1/answer",
            json={"question": SECRET_QUESTION},
            headers={"Authorization": "Bearer not.a.jwt"},
        )

    assert_no_secrets(caplog.text)
