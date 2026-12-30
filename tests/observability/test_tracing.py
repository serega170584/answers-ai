from contextlib import nullcontext

import pytest

from answers_ai.config import Settings
from answers_ai.observability import masking, tracing
from answers_ai.observability.masking import FAILED_LABEL, mask_data


def _boom(*args, **kwargs):
    raise RuntimeError("langfuse is down")


def test_trace_context_swallows_sdk_error_and_still_runs_body(monkeypatch):
    monkeypatch.setattr(tracing, "propagate_attributes", _boom)
    executed = []

    with tracing.trace_context(user_id="u1", tags=["faq"], metadata={"k": "v"}):
        executed.append(True)

    assert executed == [True]


def test_trace_context_does_not_swallow_body_exception(monkeypatch):
    monkeypatch.setattr(tracing, "propagate_attributes", _boom)

    with pytest.raises(ValueError, match="from body"):
        with tracing.trace_context(user_id="u1"):
            raise ValueError("from body")


def test_current_trace_id_returns_none_on_sdk_error(monkeypatch):
    monkeypatch.setattr(tracing, "get_client", _boom)

    assert tracing.current_trace_id() is None


def test_shutdown_does_not_raise_on_sdk_error(monkeypatch):
    monkeypatch.setattr(tracing, "get_client", _boom)

    tracing.shutdown_langfuse()  # не должно бросить исключение


def test_shutdown_does_not_raise_when_flush_fails():
    class BrokenClient:
        def flush(self):
            raise RuntimeError("flush failed")

    tracing.shutdown_langfuse(BrokenClient())  # type: ignore[arg-type]


# --- маскирование атрибутов трейса -------------------------------------------------------


class RecordingPropagate:
    """Заменяет `propagate_attributes` и запоминает, что именно ушло бы в Langfuse."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return nullcontext()


@pytest.fixture
def recorded(monkeypatch) -> RecordingPropagate:
    recorder = RecordingPropagate()
    monkeypatch.setattr(tracing, "propagate_attributes", recorder)
    return recorder


@pytest.mark.parametrize(
    ("user_id", "expected"),
    [
        ("ivan@example.com", "[EMAIL]"),
        ("+998 90 123 45 67", "[PHONE]"),
        ("4111111111111111", "[CARD]"),
        ("ivan", "ivan"),
        ("dev-user", "dev-user"),
        ("3f1c2a9e-7b4d-4c8e-9a10-2b5d6e7f8a90", "3f1c2a9e-7b4d-4c8e-9a10-2b5d6e7f8a90"),
    ],
)
def test_trace_context_masks_user_id_sent_to_langfuse(recorded, user_id, expected):
    with tracing.trace_context(user_id=user_id):
        pass

    assert recorded.calls[0]["user_id"] == expected


def test_trace_context_keeps_missing_user_id_missing(recorded):
    with tracing.trace_context(tags=["faq"]):
        pass

    assert recorded.calls[0]["user_id"] is None
    assert recorded.calls[0]["metadata"] is None


def test_trace_context_masks_metadata_and_keeps_other_values(recorded):
    metadata = {"note": "write to a@b.com", "context_found": True, "count": 3}

    with tracing.trace_context(metadata=metadata):
        pass

    assert recorded.calls[0]["metadata"] == {
        "note": "write to [EMAIL]",
        "context_found": True,
        "count": 3,
    }
    assert metadata["note"] == "write to a@b.com"  # исходный словарь не изменён


def test_trace_context_does_not_touch_tags(recorded):
    with tracing.trace_context(tags=["faq", "local-llama"]):
        pass

    assert recorded.calls[0]["tags"] == ["faq", "local-llama"]


def test_trace_context_sends_label_instead_of_user_id_when_masking_fails(
    recorded, monkeypatch, caplog
):
    def broken(text):
        raise RuntimeError("секрет внутри исключения")

    monkeypatch.setattr(masking, "mask_text", broken)
    executed = []

    with tracing.trace_context(user_id="ivan@example.com"):
        executed.append(True)

    assert executed == [True]
    assert recorded.calls[0]["user_id"] == FAILED_LABEL
    assert "ivan@example.com" not in caplog.text
    assert "секрет" not in caplog.text


def test_trace_context_sends_labels_instead_of_metadata_when_masking_fails(
    recorded, monkeypatch, caplog
):
    def broken(*, data, **kwargs):
        raise RuntimeError("секрет внутри исключения")

    monkeypatch.setattr(tracing, "mask_data", broken)
    executed = []

    with tracing.trace_context(metadata={"note": "a@b.com", "other": "x"}):
        executed.append(True)

    assert executed == [True]
    assert recorded.calls[0]["metadata"] == {"note": FAILED_LABEL, "other": FAILED_LABEL}
    assert "a@b.com" not in caplog.text
    assert "секрет" not in caplog.text


def test_init_langfuse_passes_mask_function_and_settings(monkeypatch):
    created: dict = {}

    class FakeLangfuse:
        def __init__(self, **kwargs):
            created.update(kwargs)

    monkeypatch.setattr(tracing, "Langfuse", FakeLangfuse)
    settings = Settings(
        _env_file=None,
        langfuse_host="http://langfuse.test",
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
        ollama_url="http://ollama.test/v1",
        model="m",
    )

    tracing.init_langfuse(settings)

    assert created["mask"] is mask_data
    assert created["host"] == "http://langfuse.test"
    assert created["public_key"] == "pk-test"
    assert created["secret_key"] == "sk-test"
