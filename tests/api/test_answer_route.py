import pytest
from fastapi.testclient import TestClient

from answers_ai.api.dependencies import get_answer_question
from answers_ai.domain.models import Answer
from answers_ai.main import app


class FakeUseCase:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def execute(self, question: str, user_id: str) -> Answer:
        self.calls.append((question, user_id))
        return Answer(text="Доставка 2-5 дней", trace_id="trace-123", context_found=True)


@pytest.fixture
def use_case():
    fake = FakeUseCase()
    app.dependency_overrides[get_answer_question] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_answer_question, None)


@pytest.fixture
def client(use_case):
    # без контекстного менеджера lifespan не запускается, настройки и Langfuse не нужны
    return TestClient(app)


def post(client, headers, question="Сколько идёт доставка?"):
    return client.post("/v1/answer", json={"question": question}, headers=headers)


def test_returns_answer_and_trace_id(client, use_case, auth_headers):
    response = post(client, auth_headers)

    assert response.status_code == 200
    assert response.json() == {"answer": "Доставка 2-5 дней", "trace_id": "trace-123"}
    assert use_case.calls == [("Сколько идёт доставка?", "user-1")]


def test_user_id_comes_from_token_subject(client, use_case, make_headers):
    post(client, make_headers(sub="ivan"))

    assert use_case.calls == [("Сколько идёт доставка?", "ivan")]


def test_question_is_stripped_before_use_case(client, use_case, auth_headers):
    assert post(client, auth_headers, question="  вопрос  ").status_code == 200

    assert use_case.calls == [("вопрос", "user-1")]


def test_trace_id_may_be_null(client, use_case, auth_headers):
    async def no_trace(question, user_id):
        return Answer(text="ok", trace_id=None, context_found=False)

    use_case.execute = no_trace

    assert post(client, auth_headers).json() == {"answer": "ok", "trace_id": None}


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001])
def test_invalid_question_returns_422(client, auth_headers, question):
    response = post(client, auth_headers, question=question)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["field"] for d in error["details"]] == ["question"]


def test_question_of_max_length_is_accepted(client, auth_headers):
    assert post(client, auth_headers, question="x" * 1000).status_code == 200


def test_missing_question_field_returns_422(client, auth_headers):
    response = client.post("/v1/answer", json={}, headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"][0]["field"] == "question"
