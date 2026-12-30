import pytest

from answers_ai.domain.identity import MAX_USER_ID_LENGTH, validate_user_id


@pytest.mark.parametrize(
    "value",
    [
        "user-1",
        "u",
        "dev-user",
        "3f1c2a9e-7b4d-4c8e-9a10-2b5d6e7f8a90",
        "ivan.petrov@example.com",
        "a b",  # пробел внутри допустим
        "u" * MAX_USER_ID_LENGTH,
    ],
)
def test_valid_user_id_is_returned_unchanged(value):
    assert validate_user_id(value) == value


def test_max_length_is_128():
    assert MAX_USER_ID_LENGTH == 128


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "\t",
        " user",
        "user ",
        " user ",
        "u" * (MAX_USER_ID_LENGTH + 1),
        "usér",
        "пользователь",
        "user-😀",
        "a\nb",
        "a\tb",
        "a\x00b",
        "a\x7fb",
        123,
        None,
        ["a"],
        {"a": 1},
        b"user",
    ],
    ids=repr,
)
def test_invalid_user_id_is_rejected(value):
    with pytest.raises(ValueError):
        validate_user_id(value)


@pytest.mark.parametrize("value", ["usér-секрет", " padded ", "x" * 200])
def test_error_message_does_not_contain_the_value(value):
    with pytest.raises(ValueError) as exc_info:
        validate_user_id(value)

    message = str(exc_info.value)
    assert value not in message
    assert value.strip() not in message
