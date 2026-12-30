import logging
import time
from collections import OrderedDict
from dataclasses import dataclass

import pytest
from pydantic import BaseModel

from answers_ai.observability import masking
from answers_ai.observability.masking import (
    CARD_LABEL,
    EMAIL_LABEL,
    FAILED_LABEL,
    PHONE_LABEL,
    mask_data,
    mask_text,
    safe_mask_text,
)


def luhn_number(prefix: str, length: int) -> str:
    """Номер заданной длины с верной контрольной суммой Луна."""
    body = prefix + "0" * (length - len(prefix) - 1)
    for check in "0123456789":
        candidate = body + check
        if masking._luhn_valid(candidate):
            return candidate
    raise AssertionError("не удалось подобрать контрольную цифру")


def invalid_luhn_number(prefix: str, length: int) -> str:
    """Номер заданной длины с неверной контрольной суммой."""
    valid = luhn_number(prefix, length)
    broken = valid[:-1] + str((int(valid[-1]) + 1) % 10)
    assert not masking._luhn_valid(broken)
    return broken


def spaced(number: str, separator: str = " ") -> str:
    return separator.join(number[i : i + 4] for i in range(0, len(number), 4))


# --- email -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("test@example.com", "[EMAIL]"),
        ("write to ivan.petrov+news@Example.COM please", "write to [EMAIL] please"),
        ("a@b.co", "[EMAIL]"),
        ("first@one.com and second@two.org", "[EMAIL] and [EMAIL]"),
        ("mail: user_name@sub.domain.example.com.", "mail: [EMAIL]."),
        ("почта: иван@пример.рф", "почта: [EMAIL]"),
        ("12345678901@mail.ru", "[EMAIL]"),
    ],
)
def test_email_is_masked(text, expected):
    assert mask_text(text) == expected


@pytest.mark.parametrize(
    "text",
    ["a@b", "@example.com", "user@", "user @ example.com", "just text", "user@localhost", ""],
)
def test_text_that_is_not_an_email_is_kept(text):
    assert mask_text(text) == text


# --- телефоны ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "number",
    [
        "+998 90 123 45 67",
        "+998901234567",
        "8 (900) 123-45-67",
        "+7 900 123-45-67",
        "+1 (555) 123-4567",
        "900.123.45.67",
        "01.23.45.67.89",
        "998901234567",
        "123456789",
        "(900) 123-45-67",
    ],
)
def test_phone_is_masked(number):
    assert PHONE_LABEL in mask_text(number)
    assert not any(char.isdigit() for char in mask_text(number))


def test_phone_inside_a_sentence_keeps_the_surrounding_text():
    assert (
        mask_text("Позвоните мне: +998 90 123 45 67, спасибо")
        == f"Позвоните мне: {PHONE_LABEL}, спасибо"
    )


@pytest.mark.parametrize(
    "text",
    [
        "12345678",  # 8 цифр
        "1500",
        "1 500",
        "заказ 42",
        "2024-01-15",
        "2024-01-15 10:30",
        "2024-01-15 10:30:45",
        "15.01.2024",
        "15.01.2024 10:30",
        "с 10 до 18",
        "12/25",
        "1" * 40,  # слишком длинная последовательность не считается ни телефоном, ни картой
    ],
)
def test_short_numbers_dates_and_long_digit_runs_are_kept(text):
    assert mask_text(text) == text


def test_two_phones_in_one_text():
    assert mask_text("+7 900 111-22-33 или 8 (901) 444-55-66") == f"{PHONE_LABEL} или {PHONE_LABEL}"


# --- карты -------------------------------------------------------------------------------


@pytest.mark.parametrize("length", [13, 14, 15, 16, 17, 18, 19])
def test_card_with_valid_luhn_is_masked(length):
    number = luhn_number("4", length)

    assert mask_text(number) == CARD_LABEL


@pytest.mark.parametrize("separator", [" ", "-"])
def test_card_with_separators_is_masked(separator):
    number = spaced(luhn_number("4", 16), separator)

    assert mask_text(f"Карта {number}, срок 12/25") == f"Карта {CARD_LABEL}, срок 12/25"


def test_well_known_test_card_numbers_are_masked():
    for number in ("4111111111111111", "5555555555554444", "378282246310005", "4222222222222"):
        assert mask_text(number) == CARD_LABEL


def test_card_rule_has_priority_over_phone_rule():
    # 15 цифр подходят и под телефон, но номер с верной суммой Луна считается картой
    number = luhn_number("37", 15)

    assert mask_text(number) == CARD_LABEL


@pytest.mark.parametrize("length", [16, 17, 18, 19])
def test_long_number_with_invalid_luhn_is_kept(length):
    number = invalid_luhn_number("4", length)

    assert mask_text(number) == number


@pytest.mark.parametrize("length", [13, 14, 15])
def test_number_with_invalid_luhn_in_phone_range_is_masked_as_phone(length):
    assert mask_text(invalid_luhn_number("4", length)) == PHONE_LABEL


def test_number_with_non_card_separators_is_not_a_card():
    # скобки и точки допустимы для телефона, но не для карты
    number = luhn_number("4", 13)
    text = f"{number[:4]}.{number[4:8]}.{number[8:]}"

    assert mask_text(text) == PHONE_LABEL


# --- слипшиеся числа ---------------------------------------------------------------------


def test_phone_and_card_separated_by_space_are_masked_separately():
    card = luhn_number("4", 16)

    assert mask_text(f"998901234567 {card}") == f"{PHONE_LABEL} {CARD_LABEL}"


def test_card_and_phone_separated_by_space_are_masked_separately():
    card = spaced(luhn_number("4", 16))

    assert mask_text(f"{card} 998901234567") == f"{CARD_LABEL} {PHONE_LABEL}"


def test_two_phones_without_plus_are_masked_separately():
    assert mask_text("89001112233 89004445566") == f"{PHONE_LABEL} {PHONE_LABEL}"


def test_short_number_before_a_phone_is_kept_and_phone_is_masked():
    assert mask_text("12345678 9012345678") == f"12345678 {PHONE_LABEL}"


def test_phone_inside_a_long_list_of_numbers_is_masked():
    result = mask_text("1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8")

    assert "1 2 3 4 5 6 7 8" not in result


def test_spaced_number_with_invalid_luhn_is_masked_at_least_in_part():
    # 16 цифр группами по четыре, но не карта: распознаётся только часть из 12 цифр
    number = spaced(invalid_luhn_number("4", 16))

    result = mask_text(number)

    assert PHONE_LABEL in result
    assert number[:14] not in result


def test_date_followed_by_a_phone_masks_only_the_phone():
    assert mask_text("2024-01-15 10:30 +998901234567") == f"2024-01-15 10:30 {PHONE_LABEL}"


# --- общие свойства ----------------------------------------------------------------------


def test_text_without_personal_data_is_unchanged():
    text = "Сколько идёт доставка в Ташкент? Заказ 42, сумма 1500 руб."

    assert mask_text(text) == text


def test_mixed_text_masks_every_kind():
    card = spaced(luhn_number("4", 16))
    text = f"Я ivan@example.com, тел +998 90 123 45 67, карта {card}."

    assert mask_text(text) == f"Я {EMAIL_LABEL}, тел {PHONE_LABEL}, карта {CARD_LABEL}."


def test_masking_is_idempotent():
    card = spaced(luhn_number("4", 16))
    text = f"ivan@example.com +998 90 123 45 67 {card} 2024-01-15 10:30"

    once = mask_text(text)

    assert mask_text(once) == once


def test_masked_text_has_no_original_data():
    card = luhn_number("4", 16)
    text = f"a@b.com 998901234567 {card}"

    result = mask_text(text)

    for secret in ("a@b.com", "998901234567", card):
        assert secret not in result


# --- mask_data ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Item:
    text: str
    tags: tuple[str, ...]
    count: int = 1


class Model(BaseModel):
    text: str
    count: int


def test_mask_data_walks_nested_structures_and_keeps_structure():
    data = {"args": ["mail a@b.com", 5, None, True, 1.5], "kwargs": {"note": "tel +998901234567"}}

    result = mask_data(data=data)

    assert result == {
        "args": [f"mail {EMAIL_LABEL}", 5, None, True, 1.5],
        "kwargs": {"note": f"tel {PHONE_LABEL}"},
    }


def test_mask_data_keeps_numbers_bools_and_none_unchanged():
    for value in (0, 42, 3.14, True, False, None):
        assert mask_data(data=value) is value


def test_mask_data_does_not_modify_the_original():
    original = {"list": ["a@b.com"], "text": "a@b.com"}

    mask_data(data=original)

    assert original == {"list": ["a@b.com"], "text": "a@b.com"}


def test_mask_data_handles_dataclass_instances():
    item = Item(text="mail a@b.com", tags=("x", "tel +998901234567"))

    assert mask_data(data=item) == {
        "text": f"mail {EMAIL_LABEL}",
        "tags": ["x", f"tel {PHONE_LABEL}"],
        "count": 1,
    }


def test_mask_data_handles_list_of_dataclasses():
    result = mask_data(data=[Item("a@b.com", ())])

    assert result == [{"text": EMAIL_LABEL, "tags": [], "count": 1}]


def test_mask_data_handles_pydantic_models():
    assert mask_data(data=Model(text="a@b.com", count=2)) == {"text": EMAIL_LABEL, "count": 2}


def test_mask_data_turns_tuples_and_sets_into_lists():
    assert mask_data(data=("a@b.com", "x")) == [EMAIL_LABEL, "x"]
    assert mask_data(data={"a@b.com"}) == [EMAIL_LABEL]
    assert mask_data(data=frozenset({"a@b.com"})) == [EMAIL_LABEL]


def test_mask_data_handles_mapping_subclasses():
    result = mask_data(data=OrderedDict(text="a@b.com"))

    assert result == {"text": EMAIL_LABEL}


def test_mask_data_does_not_mask_dictionary_keys():
    assert mask_data(data={"a@b.com": "x"}) == {"a@b.com": "x"}


def test_mask_data_unknown_type_becomes_masked_string():
    class Custom:
        def __str__(self) -> str:
            return "owner a@b.com"

    result = mask_data(data=Custom())

    assert result == f"owner {EMAIL_LABEL}"
    assert isinstance(result, str)


def test_mask_data_bytes_become_masked_string():
    result = mask_data(data=b"a@b.com")

    assert isinstance(result, str)
    assert "a@b.com" not in result


def test_mask_data_accepts_extra_keyword_arguments():
    assert mask_data(data="a@b.com", field="input") == EMAIL_LABEL


def test_mask_data_stops_on_self_referencing_structures():
    cyclic: list = ["a@b.com"]
    cyclic.append(cyclic)

    result = mask_data(data=cyclic)

    assert "a@b.com" not in str(result)
    assert FAILED_LABEL in str(result)


# --- safe_mask_text ----------------------------------------------------------------------


def test_safe_mask_text_masks_like_mask_text():
    assert safe_mask_text("a@b.com") == EMAIL_LABEL


def test_safe_mask_text_returns_label_instead_of_original_on_failure(monkeypatch, caplog):
    def broken(text):
        raise RuntimeError("секретный текст внутри исключения")

    monkeypatch.setattr(masking, "mask_text", broken)

    with caplog.at_level(logging.DEBUG, logger=masking.logger.name):
        result = masking.safe_mask_text("a@b.com")

    assert result == FAILED_LABEL
    assert "RuntimeError" in caplog.text
    assert "секретный" not in caplog.text
    assert "a@b.com" not in caplog.text


@pytest.mark.parametrize("value", [123, None, b"a@b.com", ["a@b.com"]])
def test_safe_mask_text_does_not_raise_on_non_strings(value):
    assert safe_mask_text(value) == FAILED_LABEL


# --- скорость ----------------------------------------------------------------------------

SIZE = 100_000
ADVERSARIAL = {
    "letters": "a" * SIZE,
    "at-signs": "a@" * (SIZE // 2),
    "digits": "1" * SIZE,
    "digit-space": "1 " * (SIZE // 2),
    "digit-dash": "1-" * (SIZE // 2),
    "parentheses": "(" * SIZE,
    "plus": "+" * SIZE,
    "dots": "a." * (SIZE // 2),
    "short-emails": "a@a." * (SIZE // 4),
    "long-local-part": ("a" * 63 + "@") * (SIZE // 64),
    "many-candidates": ("1 " * 16 + "x") * (SIZE // 33),
    "separators-only": " -().-() " * (SIZE // 9),
    "digits-with-letters": ("1" * 31 + "x") * (SIZE // 32),
}


@pytest.mark.parametrize("name", list(ADVERSARIAL))
def test_adversarial_input_is_processed_within_one_second(name):
    text = ADVERSARIAL[name]
    assert len(text) >= SIZE - 100

    started = time.perf_counter()
    result = mask_text(text)
    elapsed = time.perf_counter() - started

    assert isinstance(result, str)
    assert elapsed < 1.0, f"{name}: {elapsed:.2f} с"


def test_masking_scales_roughly_linearly():
    small = "a@" * 5_000
    large = "a@" * 100_000

    started = time.perf_counter()
    mask_text(small)
    small_time = time.perf_counter() - started
    started = time.perf_counter()
    mask_text(large)
    large_time = time.perf_counter() - started

    # рост в 20 раз по длине не должен давать рост по времени больше чем в 200 раз
    assert large_time < max(small_time, 0.001) * 200
