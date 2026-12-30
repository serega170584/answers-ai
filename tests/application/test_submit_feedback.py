import pytest

from answers_ai.application.submit_feedback import SubmitFeedback


class RecordingSink:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self._error = error

    def record(self, trace_id, user_id, helpful, comment):
        self.calls.append((trace_id, user_id, helpful, comment))
        if self._error:
            raise self._error


def test_arguments_reach_the_sink_unchanged():
    sink = RecordingSink()

    result = SubmitFeedback(sink).execute("a" * 32, "ivan", True, "Спасибо, a@b.com")

    assert result is None
    assert sink.calls == [("a" * 32, "ivan", True, "Спасибо, a@b.com")]


@pytest.mark.parametrize("helpful", [True, False])
def test_negative_and_positive_feedback_are_passed(helpful):
    sink = RecordingSink()

    SubmitFeedback(sink).execute("b" * 32, "ivan", helpful, None)

    assert sink.calls == [("b" * 32, "ivan", helpful, None)]


def test_each_call_is_passed_separately():
    sink = RecordingSink()
    use_case = SubmitFeedback(sink)

    use_case.execute("a" * 32, "ivan", True, None)
    use_case.execute("a" * 32, "ivan", False, "передумал")

    assert [call[2] for call in sink.calls] == [True, False]


def test_sink_errors_are_not_swallowed_by_the_use_case():
    # порт обязан сам не бросать исключений, use case ничего не скрывает
    sink = RecordingSink(error=RuntimeError("storage is down"))

    with pytest.raises(RuntimeError, match="storage is down"):
        SubmitFeedback(sink).execute("a" * 32, "ivan", True, None)
