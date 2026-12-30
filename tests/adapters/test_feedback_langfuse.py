import logging

import pytest
from langfuse import Langfuse

from answers_ai.adapters.feedback_langfuse import (
    SCORE_NAME,
    LangfuseFeedbackSink,
    score_id_for,
)
from answers_ai.observability import masking
from answers_ai.observability.masking import FAILED_LABEL

TRACE_ID = "0123456789abcdef0123456789abcdef"
OTHER_TRACE_ID = "fedcba9876543210fedcba9876543210"


class FakeClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._error = error

    def create_score(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error


def record(client, **overrides):
    arguments = {
        "trace_id": TRACE_ID,
        "user_id": "ivan",
        "helpful": True,
        "comment": "хороший ответ",
    }
    arguments.update(overrides)
    LangfuseFeedbackSink(client).record(**arguments)
    return client.calls[0] if client.calls else None


# --- что записывается --------------------------------------------------------------------


def test_positive_feedback_is_recorded_as_boolean_score():
    call = record(FakeClient())

    assert call["trace_id"] == TRACE_ID
    assert call["name"] == SCORE_NAME == "user-feedback"
    assert call["value"] == 1
    assert call["data_type"] == "BOOLEAN"
    assert call["comment"] == "хороший ответ"
    assert call["metadata"] == {"author": "ivan"}


def test_negative_feedback_has_value_zero():
    assert record(FakeClient(), helpful=False)["value"] == 0


@pytest.mark.parametrize(("helpful", "expected"), [(True, 1), (False, 0)])
def test_value_is_an_integer_not_a_bool(helpful, expected):
    value = record(FakeClient(), helpful=helpful)["value"]

    assert value == expected
    assert type(value) is int


def test_missing_comment_is_recorded_as_none():
    assert record(FakeClient(), comment=None)["comment"] is None


def test_score_is_recorded_once_per_call():
    client = FakeClient()

    record(client)

    assert len(client.calls) == 1


# --- маскирование ------------------------------------------------------------------------


def test_comment_is_masked_before_sending():
    comment = "Пишите на ivan.petrov@example.com или звоните +998 90 123 45 67"

    sent = record(FakeClient(), comment=comment)["comment"]

    assert sent == "Пишите на [EMAIL] или звоните [PHONE]"


def test_author_is_masked_before_sending():
    call = record(FakeClient(), user_id="ivan.petrov@example.com")

    assert call["metadata"] == {"author": "[EMAIL]"}
    assert "ivan.petrov" not in str(call)


def test_masking_failure_sends_labels_instead_of_original(monkeypatch):
    def broken(text):
        raise RuntimeError("секрет внутри исключения")

    monkeypatch.setattr(masking, "mask_text", broken)

    call = record(FakeClient(), user_id="ivan@example.com", comment="a@b.com")

    assert call["comment"] == FAILED_LABEL
    assert call["metadata"] == {"author": FAILED_LABEL}
    assert "a@b.com" not in str(call)
    assert "ivan@example.com" not in str(call)


# --- идентификатор оценки ----------------------------------------------------------------


def test_same_user_and_trace_give_the_same_score_id():
    first = record(FakeClient(), helpful=True)["score_id"]
    second = record(FakeClient(), helpful=False, comment="передумал")["score_id"]

    assert first == second


def test_different_users_give_different_score_ids():
    assert score_id_for(TRACE_ID, "ivan") != score_id_for(TRACE_ID, "petr")


def test_different_traces_give_different_score_ids():
    assert score_id_for(TRACE_ID, "ivan") != score_id_for(OTHER_TRACE_ID, "ivan")


def test_users_with_the_same_masked_name_keep_different_score_ids():
    # в Langfuse оба автора выглядят как [EMAIL], но оценки не должны затирать друг друга
    first = record(FakeClient(), user_id="ivan@example.com")["score_id"]
    second = record(FakeClient(), user_id="petr@example.com")["score_id"]

    assert first != second


def test_score_id_has_stable_format_and_does_not_reveal_user():
    score_id = score_id_for(TRACE_ID, "ivan.petrov@example.com")

    assert score_id.startswith("fb-")
    assert len(score_id) == 3 + 32
    assert all(char in "0123456789abcdef" for char in score_id[3:])
    assert "ivan" not in score_id
    assert "example" not in score_id


# --- сбои --------------------------------------------------------------------------------


def test_client_failure_is_swallowed(caplog):
    client = FakeClient(error=RuntimeError("langfuse is down"))

    with caplog.at_level(logging.DEBUG):
        LangfuseFeedbackSink(client).record(TRACE_ID, "ivan", True, "комментарий")

    assert len(client.calls) == 1
    assert "RuntimeError" in caplog.text


def test_client_failure_log_does_not_contain_comment_or_error_text(caplog):
    client = FakeClient(error=RuntimeError("не удалось отправить: секретный комментарий"))

    with caplog.at_level(logging.DEBUG):
        LangfuseFeedbackSink(client).record(TRACE_ID, "ivan", True, "секретный комментарий")

    assert "секретный комментарий" not in caplog.text
    assert "не удалось отправить" not in caplog.text


def test_real_client_with_disabled_tracing_does_not_fail():
    # в тестах трейсинг выключен (tests/conftest.py): create_score ничего не делает
    client = Langfuse(public_key="pk-feedback-test", secret_key="sk-feedback-test")

    LangfuseFeedbackSink(client).record(TRACE_ID, "ivan", True, "комментарий")
