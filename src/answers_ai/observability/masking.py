"""Маскирование персональных данных перед отправкой в Langfuse.

Модуль не зависит от Langfuse и FastAPI. Распознаются email, телефоны и номера банковских карт.
Имена, адреса и прочие данные, для которых нужен разбор текста, не распознаются.

Все повторы в шаблонах ограничены сверху, поэтому время обработки растёт линейно с длиной
строки и не зависит от того, как составлен текст.
"""

import dataclasses
import logging
import re
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger(__name__)

EMAIL_LABEL = "[EMAIL]"
PHONE_LABEL = "[PHONE]"
CARD_LABEL = "[CARD]"
FAILED_LABEL = "[MASKING_FAILED]"

PHONE_MIN_DIGITS = 9
PHONE_MAX_DIGITS = 15
CARD_MIN_DIGITS = 13
CARD_MAX_DIGITS = 19
MAX_DEPTH = 50

_EMAIL = re.compile(r"[\w.+%-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")

# Кандидат на телефон или карту: цифры с разделителями (пробел, дефис, точка, скобки), не менее
# одной цифры, начало и конец на цифре (допустимы ведущие "+" и "("). ASCII-флаг: только 0-9.
_NUMBER = re.compile(r"(?<!\d)[+(]{0,2}\d(?:[\d ()\-.]{0,30}\d)?(?!\d)", re.ASCII)

_CARD_SEPARATORS = frozenset("0123456789 -")

# Даты (в том числе с временем) телефонами не считаются: "2024-01-15 10:30", "15.01.2024 10:30".
_DATE_PREFIX = re.compile(r"[+(]{0,2}(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        number = int(char)
        if index % 2 == 1:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def _classify(text: str) -> str | None:
    """Метка для кандидата или `None`, если это не карта и не телефон."""
    digits = "".join(char for char in text if char.isdigit())
    count = len(digits)

    # Карта проверяется раньше телефона: 15 цифр с верной суммой Луна это карта.
    if (
        CARD_MIN_DIGITS <= count <= CARD_MAX_DIGITS
        and set(text) <= _CARD_SEPARATORS
        and _luhn_valid(digits)
    ):
        return CARD_LABEL
    if PHONE_MIN_DIGITS <= count <= PHONE_MAX_DIGITS and not _DATE_PREFIX.match(text):
        return PHONE_LABEL
    return None


def _split_candidate(text: str) -> str:
    """Разбирает кандидата, в котором слиплись несколько чисел ("89001112233 89004445566").

    Сначала ищется самый длинный префикс, который распознаётся как телефон или карта, а остаток
    разбирается заново. Если такого префикса нет, первая группа цифр остаётся как есть, а
    остальное разбирается заново. Каждый шаг укорачивает текст, поэтому разбор конечен.
    """
    digits_seen = 0
    first_separator = -1
    cuts: list[int] = []
    for index, char in enumerate(text):
        if char.isdigit():
            digits_seen += 1
        else:
            if first_separator < 0 and digits_seen > 0:
                first_separator = index
            if digits_seen >= PHONE_MIN_DIGITS:
                cuts.append(index)

    for index in reversed(cuts):
        label = _classify(text[:index])
        if label is not None:
            return label + _NUMBER.sub(_replace_number, text[index:])

    if first_separator < 0:
        return text  # одна длинная последовательность цифр без разделителей
    head, rest = text[: first_separator + 1], text[first_separator + 1 :]
    return head + _NUMBER.sub(_replace_number, rest)


def _replace_number(match: re.Match[str]) -> str:
    text = match.group()
    label = _classify(text)
    if label is not None:
        return label
    digit_count = sum(char.isdigit() for char in text)
    if digit_count > PHONE_MAX_DIGITS:
        return _split_candidate(text)
    return text


def mask_text(text: str) -> str:
    """Заменяет email, телефоны и номера карт на метки. Повторный вызов результат не меняет."""
    return _NUMBER.sub(_replace_number, _EMAIL.sub(EMAIL_LABEL, text))


def safe_mask_text(text: str) -> str:
    """Как `mask_text`, но без исключений: при сбое возвращает метку, а не исходный текст."""
    try:
        return mask_text(text)
    except Exception as exc:  # noqa: BLE001 - защитный перехват, текст в лог не пишем
        logger.error("Не удалось замаскировать текст: %s", type(exc).__name__)
        return FAILED_LABEL


def _mask_value(value: Any, depth: int) -> Any:
    if depth > MAX_DEPTH:
        return FAILED_LABEL
    if isinstance(value, str):
        return mask_text(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, Mapping):
        return {key: _mask_value(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_mask_value(item, depth + 1) for item in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _mask_value(getattr(value, field.name), depth + 1)
            for field in dataclasses.fields(value)
        }
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return _mask_value(model_dump(), depth + 1)
    # Неизвестный тип: исходный объект наружу не отдаём, только замаскированное строковое
    # представление.
    return mask_text(str(value))


def mask_data(*, data: Any, **kwargs: Any) -> Any:
    """Функция маски для клиента Langfuse (`MaskFunction`).

    Langfuse передаёт сюда значения до сериализации, в том числе объекты приложения (dataclass).
    Структура сохраняется: словари остаются словарями, последовательности становятся списками,
    числа, `bool` и `None` не меняются. Ключи словарей не маскируются.
    Исключений функция не перехватывает: при сбое Langfuse подставит заглушку вместо данных.
    """
    return _mask_value(data, 0)
