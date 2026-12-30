import pytest

from answers_ai.domain.errors import (
    AuthError,
    InvalidToken,
    LLMBadResponse,
    LLMError,
    LLMUnavailable,
    TokenExpired,
)
from answers_ai.domain.models import Principal, Readiness


@pytest.mark.parametrize("error_class", [LLMUnavailable, LLMBadResponse])
def test_specific_errors_are_llm_errors(error_class):
    assert issubclass(error_class, LLMError)
    assert issubclass(error_class, Exception)


def test_errors_are_not_related_to_each_other():
    assert not issubclass(LLMUnavailable, LLMBadResponse)
    assert not issubclass(LLMBadResponse, LLMUnavailable)


@pytest.mark.parametrize(
    ("error_class", "reason"),
    [(LLMUnavailable, "timeout"), (LLMBadResponse, "empty_completion")],
)
def test_reason_is_available_as_attribute(error_class, reason):
    assert error_class(reason).reason == reason


@pytest.mark.parametrize(
    ("error_class", "reason", "expected"),
    [
        (LLMUnavailable, "timeout", "LLMUnavailable: timeout"),
        (LLMBadResponse, "no_choices", "LLMBadResponse: no_choices"),
    ],
)
def test_str_contains_class_name_and_reason(error_class, reason, expected):
    # именно str(e) Langfuse записывает в status_message спана
    assert str(error_class(reason)) == expected


def test_error_can_be_chained_with_original_exception():
    original = TimeoutError("boom")

    with pytest.raises(LLMUnavailable) as exc_info:
        try:
            raise original
        except TimeoutError as exc:
            raise LLMUnavailable("timeout") from exc

    assert exc_info.value.__cause__ is original


def test_readiness_defaults_to_no_reason():
    assert Readiness(ready=True) == Readiness(ready=True, reason=None)
    assert Readiness(ready=False, reason="unreachable").reason == "unreachable"


@pytest.mark.parametrize("error_class", [TokenExpired, InvalidToken])
def test_auth_errors_are_auth_errors(error_class):
    assert issubclass(error_class, AuthError)
    assert issubclass(error_class, Exception)


def test_auth_errors_are_not_related_to_each_other_or_to_llm_errors():
    assert not issubclass(TokenExpired, InvalidToken)
    assert not issubclass(InvalidToken, TokenExpired)
    assert not issubclass(AuthError, LLMError)
    assert not issubclass(LLMError, AuthError)


@pytest.mark.parametrize(
    ("error_class", "reason", "expected"),
    [
        (TokenExpired, "ExpiredSignatureError", "TokenExpired: ExpiredSignatureError"),
        (InvalidToken, "invalid_subject", "InvalidToken: invalid_subject"),
    ],
)
def test_auth_error_str_contains_class_name_and_reason(error_class, reason, expected):
    error = error_class(reason)

    assert error.reason == reason
    assert str(error) == expected


def test_auth_error_can_be_chained_with_original_exception():
    original = ValueError("boom")

    with pytest.raises(InvalidToken) as exc_info:
        try:
            raise original
        except ValueError as exc:
            raise InvalidToken("DecodeError") from exc

    assert exc_info.value.__cause__ is original


def test_principal_holds_user_id():
    assert Principal(user_id="user-1").user_id == "user-1"
    assert Principal(user_id="a") == Principal(user_id="a")
