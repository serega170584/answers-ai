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
    app.dependency_overrides.clear()


@pytest.fixture
def client(use_case):
    # без контекстного менеджера lifespan не запускается, настройки и Langfuse не нужны
    return TestClient(app)


def post(client, question="Сколько идёт доставка?", headers=None):
    headers = {"X-User-Id": "user-1"} if headers is None else headers
    return client.post("/v1/answer", json={"question": question}, headers=headers)


def test_returns_answer_and_trace_id(client, use_case):
    response = post(client)

    assert response.status_code == 200
    assert response.json() == {"answer": "Доставка 2-5 дней", "trace_id": "trace-123"}
    assert use_case.calls == [("Сколько идёт доставка?", "user-1")]


def test_question_is_stripped_before_use_case(client, use_case):
    assert post(client, question="  вопрос  ").status_code == 200

    assert use_case.calls == [("вопрос", "user-1")]


def test_trace_id_may_be_null(client, use_case):
    async def no_trace(question, user_id):
        return Answer(text="ok", trace_id=None, context_found=False)

    use_case.execute = no_trace

    assert post(client).json() == {"answer": "ok", "trace_id": None}


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001])
def test_invalid_question_returns_422(client, question):
    response = post(client, question=question)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["field"] for d in error["details"]] == ["question"]


def test_question_of_max_length_is_accepted(client):
    assert post(client, question="x" * 1000).status_code == 200


def test_missing_question_field_returns_422(client):
    response = client.post("/v1/answer", json={}, headers={"X-User-Id": "user-1"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["details"][0]["field"] == "question"


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-User-Id": ""}, {"X-User-Id": "   "}, {"X-User-Id": "u" * 129}],
)
def test_missing_or_invalid_user_id_returns_400(client, use_case, headers):
    response = post(client, headers=headers)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_user_id"
    assert use_case.calls == []


def test_user_id_of_max_length_is_accepted(client):
    assert post(client, headers={"X-User-Id": "u" * 128}).status_code == 200


def test_non_ascii_user_id_returns_400(client):
    # HTTP-заголовки передаются в latin-1, поэтому отправляем байты
    response = post(client, headers={"X-User-Id": "usér".encode("latin-1")})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_user_id"
