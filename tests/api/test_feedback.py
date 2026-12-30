import ast
import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from answers_ai.adapters.feedback_langfuse import LangfuseFeedbackSink
from answers_ai.api.dependencies import get_submit_feedback
from answers_ai.application.submit_feedback import SubmitFeedback
from answers_ai.main import app

TRACE_ID = "0123456789abcdef0123456789abcdef"
SRC = Path(__file__).resolve().parents[2] / "src" / "answers_ai"


class RecordingUseCase:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def execute(self, **kwargs) -> None:
        self.calls.append(kwargs)


class FakeLangfuseClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._error = error

    def create_score(self, **kwargs) -> None:
        self.calls.append(kwargs)
        if self._error:
            raise self._error


@pytest.fixture
def use_case():
    recording = RecordingUseCase()
    app.dependency_overrides[get_submit_feedback] = lambda: recording
    yield recording
    app.dependency_overrides.pop(get_submit_feedback, None)


@pytest.fixture
def client(use_case):
    return TestClient(app, raise_server_exceptions=False)


def post(client, headers, **body):
    payload = {"trace_id": TRACE_ID, "value": 1}
    payload.update(body)
    # поле со значением Ellipsis означает "не передавать"
    payload = {key: value for key, value in payload.items() if value is not ...}
    return client.post("/v1/feedback", json=payload, headers=headers)


def assert_validation_error(response, field):
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in [detail["field"] for detail in error["details"]]


# --- успешная оценка ---------------------------------------------------------------------


def test_feedback_is_accepted(client, use_case, auth_headers):
    response = post(client, auth_headers, comment="Спасибо")

    assert response.status_code == 202
    assert response.json() == {"status": "accepted"}
    assert use_case.calls == [
        {"trace_id": TRACE_ID, "user_id": "user-1", "helpful": True, "comment": "Спасибо"}
    ]


@pytest.mark.parametrize(("value", "helpful"), [(1, True), (0, False)])
def test_value_maps_to_helpful_flag(client, use_case, auth_headers, value, helpful):
    assert post(client, auth_headers, value=value).status_code == 202

    assert use_case.calls[0]["helpful"] is helpful


def test_user_comes_from_token_subject(client, use_case, make_headers):
    post(client, make_headers(sub="ivan"))

    assert use_case.calls[0]["user_id"] == "ivan"


def test_comment_is_optional(client, use_case, auth_headers):
    assert post(client, auth_headers).status_code == 202

    assert use_case.calls[0]["comment"] is None


def test_null_comment_is_accepted(client, use_case, auth_headers):
    assert post(client, auth_headers, comment=None).status_code == 202

    assert use_case.calls[0]["comment"] is None


@pytest.mark.parametrize("comment", ["", "   ", "\n\t "])
def test_blank_comment_means_no_comment(client, use_case, auth_headers, comment):
    assert post(client, auth_headers, comment=comment).status_code == 202

    assert use_case.calls[0]["comment"] is None


def test_comment_is_stripped(client, use_case, auth_headers):
    post(client, auth_headers, comment="  полезно  ")

    assert use_case.calls[0]["comment"] == "полезно"


def test_comment_of_max_length_is_accepted(client, use_case, auth_headers):
    assert post(client, auth_headers, comment="я" * 1000).status_code == 202


# --- валидация ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [True, False, "1", "0", 2, -1, 1.5, 1.0, None, [1], {"v": 1}, ...],
    ids=repr,
)
def test_invalid_value_is_rejected(client, use_case, auth_headers, value):
    response = post(client, auth_headers, value=value)

    assert_validation_error(response, "value")
    assert use_case.calls == []


@pytest.mark.parametrize(
    "trace_id",
    [
        "",
        "abc",
        "a" * 31,
        "a" * 33,
        "A" * 32,  # заглавные буквы
        "g" * 32,  # не hex-символ
        "a" * 31 + "-",
        " " + "a" * 31,
        "a" * 32 + "\n",
        "a" * 32 + " ",
        123,
        None,
        ["a" * 32],
        ...,
    ],
    ids=repr,
)
def test_invalid_trace_id_is_rejected(client, use_case, auth_headers, trace_id):
    response = post(client, auth_headers, trace_id=trace_id)

    assert_validation_error(response, "trace_id")
    assert use_case.calls == []


def test_comment_longer_than_limit_is_rejected(client, use_case, auth_headers):
    response = post(client, auth_headers, comment="я" * 1001)

    assert_validation_error(response, "comment")
    assert use_case.calls == []


@pytest.mark.parametrize("comment", [123, ["текст"], {"text": "x"}, True], ids=repr)
def test_non_string_comment_is_rejected(client, use_case, auth_headers, comment):
    assert_validation_error(post(client, auth_headers, comment=comment), "comment")


def test_empty_body_is_rejected(client, use_case, auth_headers):
    response = client.post("/v1/feedback", json={}, headers=auth_headers)

    assert response.status_code == 422
    fields = [detail["field"] for detail in response.json()["error"]["details"]]
    assert {"trace_id", "value"} <= set(fields)


def test_validation_error_does_not_echo_client_values(client, use_case, auth_headers):
    secrets = {
        "comment": "СЕКРЕТНЫЙ-КОММЕНТАРИЙ" * 60,
        "trace_id": "СЕКРЕТНЫЙ-ТРЕЙС",
        "value": "СЕКРЕТНОЕ-ЗНАЧЕНИЕ",
    }

    response = post(client, auth_headers, **secrets)

    assert response.status_code == 422
    for secret in secrets.values():
        assert secret not in response.text
    assert "СЕКРЕТН" not in response.text


# --- аутентификация ----------------------------------------------------------------------


def test_feedback_requires_a_token(client, use_case):
    response = post(client, headers=None)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"
    assert response.headers["www-authenticate"] == "Bearer"
    assert use_case.calls == []


@pytest.mark.parametrize(
    ("authorization", "code"),
    [
        ("Bearer not.a.jwt", "invalid_token"),
        ("Basic dXNlcjpwYXNz", "missing_token"),
    ],
)
def test_feedback_rejects_bad_credentials(client, use_case, authorization, code):
    response = post(client, {"Authorization": authorization})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == code
    assert use_case.calls == []


def test_expired_token_is_rejected(client, use_case, make_headers):
    response = post(client, make_headers(exp_in=-60))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"
    assert use_case.calls == []


def test_x_user_id_header_cannot_replace_the_token(client, use_case):
    response = post(client, {"X-User-Id": "user-1"})

    assert response.status_code == 401
    assert use_case.calls == []


def test_valid_json_with_invalid_fields_without_token_gets_401_not_422(client, use_case):
    response = post(client, headers=None, value=5, trace_id="bad")

    assert response.status_code == 401


def test_get_is_not_allowed(client, use_case, auth_headers):
    response = client.get("/v1/feedback", headers=auth_headers)

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "http_error"


# --- логи и трассировка ------------------------------------------------------------------


@pytest.mark.parametrize("comment", ["СЕКРЕТНЫЙ-КОММЕНТАРИЙ ivan@example.com", "я" * 1500])
def test_comment_is_not_logged(client, use_case, auth_headers, caplog, comment):
    with caplog.at_level(logging.DEBUG):
        post(client, auth_headers, comment=comment)

    assert "СЕКРЕТНЫЙ" not in caplog.text
    assert "ivan@example.com" not in caplog.text
    assert "я" * 50 not in caplog.text


def test_feedback_code_does_not_create_traces():
    # оценка не должна создавать трейсы Langfuse: код пути оценки не использует tracing
    for relative in ("api/routes/feedback.py", "application/submit_feedback.py"):
        tree = ast.parse((SRC / relative).read_text(encoding="utf-8"))
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        assert "answers_ai.observability.tracing" not in imported, relative
        assert "langfuse" not in imported, relative


# --- сквозная проверка с настоящим use case и адаптером ----------------------------------


@pytest.fixture
def real_wiring():
    langfuse = FakeLangfuseClient()
    wired = SubmitFeedback(LangfuseFeedbackSink(langfuse))
    app.dependency_overrides[get_submit_feedback] = lambda: wired
    yield langfuse
    app.dependency_overrides.pop(get_submit_feedback, None)


def test_score_is_written_with_masked_comment_and_author(real_wiring, make_headers):
    client = TestClient(app)
    comment = "Пишите на ivan.petrov@example.com, тел. +998 90 123 45 67"

    response = post(client, make_headers(sub="ivan.petrov@example.com"), comment=comment)

    assert response.status_code == 202
    (call,) = real_wiring.calls
    assert call["trace_id"] == TRACE_ID
    assert call["name"] == "user-feedback"
    assert call["value"] == 1
    assert call["comment"] == "Пишите на [EMAIL], тел. [PHONE]"
    assert call["metadata"] == {"author": "[EMAIL]"}
    assert "ivan.petrov" not in json.dumps(call, ensure_ascii=False)


def test_repeated_feedback_from_one_user_reuses_the_score_id(real_wiring, make_headers):
    client = TestClient(app)

    post(client, make_headers(sub="ivan"), value=1)
    post(client, make_headers(sub="ivan"), value=0, comment="передумал")

    first, second = real_wiring.calls
    assert first["score_id"] == second["score_id"]
    assert (first["value"], second["value"]) == (1, 0)


def test_feedback_from_different_users_uses_different_score_ids(real_wiring, make_headers):
    client = TestClient(app)

    post(client, make_headers(sub="ivan"))
    post(client, make_headers(sub="petr"))

    first, second = real_wiring.calls
    assert first["score_id"] != second["score_id"]


def test_langfuse_failure_still_returns_202(make_headers, caplog):
    langfuse = FakeLangfuseClient(error=RuntimeError("langfuse is down"))
    wired = SubmitFeedback(LangfuseFeedbackSink(langfuse))
    app.dependency_overrides[get_submit_feedback] = lambda: wired
    try:
        with caplog.at_level(logging.DEBUG):
            response = post(
                TestClient(app, raise_server_exceptions=False),
                make_headers(),
                comment="СЕКРЕТНЫЙ-КОММЕНТАРИЙ",
            )
    finally:
        app.dependency_overrides.pop(get_submit_feedback, None)

    assert response.status_code == 202
    assert len(langfuse.calls) == 1
    assert "СЕКРЕТНЫЙ" not in caplog.text
