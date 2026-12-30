from answers_ai.domain.ports import FeedbackSink


class SubmitFeedback:
    """Принимает оценку ответа от пользователя.

    Сейчас это тонкая обёртка над портом. Она нужна, чтобы слой API не зависел от хранилища
    оценок, и как место, куда позже добавится проверка принадлежности трейса пользователю.
    """

    def __init__(self, sink: FeedbackSink) -> None:
        self._sink = sink

    def execute(self, trace_id: str, user_id: str, helpful: bool, comment: str | None) -> None:
        self._sink.record(trace_id, user_id, helpful, comment)
