import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.observability.test_masking import luhn_number, spaced

PROBE = Path(__file__).resolve().parents[1] / "probes" / "masking_probe.py"

CARD = luhn_number("4", 16)
CARD_SPACED = spaced(CARD)
EMAIL = "client.secret@example.com"
PHONE = "+998 90 123 45 67"
PHONE_DIGITS = "998901234567"
SUB_EMAIL = "ivan.petrov@example.com"
REPLY_EMAIL = "reply.person@example.org"
REPLY_PHONE = "8 (900) 555-44-33"

QUESTION = f"Сколько идёт доставка? Мой email {EMAIL}, телефон {PHONE}, карта {CARD_SPACED}."
REPLY = f"Доставка 2-5 дней. Свяжемся: {REPLY_EMAIL} или {REPLY_PHONE}."

# всё, чего не должно быть ни в спанах, ни в HTTP-запросах SDK к Langfuse
SECRETS = [
    EMAIL,
    PHONE,
    PHONE_DIGITS,
    CARD,
    CARD_SPACED,
    SUB_EMAIL,
    REPLY_EMAIL,
    REPLY_PHONE,
    "client.secret",
    "ivan.petrov",
    "reply.person",
]


def run_probe(mode="normal", user_id=SUB_EMAIL, question=QUESTION, reply=REPLY):
    payload = {"mode": mode, "question": question, "user_id": user_id, "reply": reply}
    result = subprocess.run(
        [sys.executable, str(PROBE), json.dumps(payload)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    line = next(line for line in result.stdout.splitlines() if line.startswith("RESULT:"))
    return json.loads(line[len("RESULT:") :])


def everything_sent_to_langfuse(result) -> str:
    """Все строки, которые ушли бы в Langfuse: атрибуты спанов и тела HTTP-запросов SDK."""
    parts = [json.dumps(span["attributes"], ensure_ascii=False) for span in result["spans"]]
    parts += [request["body"] for request in result["http_requests"]]
    return "\n".join(parts)


def span(result, name):
    return next(item for item in result["spans"] if item["name"] == name)["attributes"]


@pytest.fixture(scope="module")
def normal():
    return run_probe()


@pytest.fixture(scope="module")
def broken():
    return run_probe(mode="broken")


# --- контроль чувствительности проверок --------------------------------------------------


def test_control_run_without_masking_leaks_data():
    # Если эта проверка перестанет находить утечку, остальные тесты файла ничего не доказывают.
    result = run_probe(mode="unmasked")
    sent = everything_sent_to_langfuse(result)

    for secret in (EMAIL, CARD_SPACED, SUB_EMAIL, REPLY_EMAIL):
        assert secret in sent, f"контрольный прогон не нашёл: {secret}"


# --- маскирование включено ---------------------------------------------------------------


def test_all_expected_spans_are_exported(normal):
    assert {item["name"] for item in normal["spans"]} == {"answer", "retrieve", "faq-answer"}


def test_langfuse_receives_no_personal_data(normal):
    sent = everything_sent_to_langfuse(normal)

    for secret in SECRETS:
        assert secret not in sent, f"в Langfuse ушло: {secret}"


def test_input_of_every_span_is_masked_with_labels(normal):
    for name in ("answer", "retrieve"):
        text = span(normal, name)["langfuse.observation.input"]
        assert "[EMAIL]" in text
        assert "[PHONE]" in text
        assert "[CARD]" in text


def test_model_call_is_masked_in_input_and_output(normal):
    generation = span(normal, "faq-answer")

    assert "[EMAIL]" in generation["langfuse.observation.input"]
    assert "[CARD]" in generation["langfuse.observation.input"]
    assert "[EMAIL]" in generation["langfuse.observation.output"]
    assert "[PHONE]" in generation["langfuse.observation.output"]


def test_output_of_root_span_is_masked(normal):
    # результат use case это объект приложения (dataclass): маска должна разбирать такие объекты
    output = span(normal, "answer")["langfuse.observation.output"]

    assert REPLY_EMAIL not in output
    assert "[EMAIL]" in output
    assert "[PHONE]" in output


def test_user_id_with_email_is_masked_in_every_span(normal):
    for item in normal["spans"]:
        assert item["attributes"]["user.id"] == "[EMAIL]"


def test_plain_user_id_is_sent_unchanged():
    result = run_probe(user_id="ivan")

    assert all(item["attributes"]["user.id"] == "ivan" for item in result["spans"])


def test_uuid_user_id_is_sent_unchanged():
    uuid = "3f1c2a9e-7b4d-4c8e-9a10-2b5d6e7f8a90"

    result = run_probe(user_id=uuid)

    assert all(item["attributes"]["user.id"] == uuid for item in result["spans"])


def test_non_personal_data_stays_readable(normal):
    # маскируются только персональные данные: вопрос про доставку и документ остаются
    # в атрибутах русский текст записан JSON-экранированием, поэтому разбираем JSON
    arguments = json.loads(span(normal, "answer")["langfuse.observation.input"])["args"]

    assert arguments[0].startswith("Сколько идёт доставка?")
    assert normal["context_found"] is True


# --- клиент и модель получают настоящие данные -------------------------------------------


def test_client_receives_unmasked_answer(normal):
    assert normal["answer_text"] == REPLY


def test_model_receives_original_question(normal):
    messages = normal["model_requests"][0]["messages"]
    user_message = next(item for item in messages if item["role"] == "user")

    assert user_message["content"] == QUESTION
    assert EMAIL in user_message["content"]
    assert CARD_SPACED in user_message["content"]


# --- сбой маскирования -------------------------------------------------------------------


def test_masking_failure_does_not_break_the_request(broken):
    assert broken["answer_text"] == REPLY


def test_masking_failure_does_not_leak_data_to_langfuse(broken):
    sent = everything_sent_to_langfuse(broken)

    for secret in SECRETS:
        assert secret not in sent, f"в Langfuse ушло: {secret}"


def test_masking_failure_replaces_data_with_placeholders(broken):
    for name in ("answer", "retrieve", "faq-answer"):
        attributes = span(broken, name)
        assert "fully masked" in attributes["langfuse.observation.input"]

    for item in broken["spans"]:
        assert item["attributes"]["user.id"] == "[MASKING_FAILED]"


def test_masking_failure_still_gives_the_model_original_question(broken):
    messages = broken["model_requests"][0]["messages"]

    assert any(EMAIL in item["content"] for item in messages)
