import pytest

from answers_ai.observability import tracing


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
