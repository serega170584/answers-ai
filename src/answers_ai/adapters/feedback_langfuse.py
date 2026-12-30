import hashlib
import logging
from typing import Any

from answers_ai.observability.masking import safe_mask_text

logger = logging.getLogger(__name__)

SCORE_NAME = "user-feedback"
SCORE_DATA_TYPE = "BOOLEAN"


def score_id_for(trace_id: str, user_id: str) -> str:
    """Идентификатор оценки: один для пары (трейс, пользователь).

    Повторная оценка того же пользователя приходит с тем же идентификатором и заменяет прежнюю,
    а оценки разных пользователей не пересекаются. Из хеша `user_id` восстановить нельзя.
    """
    digest = hashlib.sha256(f"{trace_id}:{user_id}".encode()).hexdigest()
    return f"fb-{digest[:32]}"


class LangfuseFeedbackSink:
    """Записывает оценку ответа в Langfuse как score `user-feedback` к трейсу.

    Комментарий и автор оценки маскируются здесь: параметр `mask` клиента Langfuse их не
    закрывает. `create_score` только ставит оценку в очередь и сразу возвращается, поэтому
    недоступность Langfuse запрос не задерживает.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def record(self, trace_id: str, user_id: str, helpful: bool, comment: str | None) -> None:
        try:
            self._client.create_score(
                trace_id=trace_id,
                name=SCORE_NAME,
                value=1 if helpful else 0,
                data_type=SCORE_DATA_TYPE,
                comment=None if comment is None else safe_mask_text(comment),
                metadata={"author": safe_mask_text(user_id)},
                score_id=score_id_for(trace_id, user_id),
            )
        except Exception as exc:  # noqa: BLE001 - сбой Langfuse не должен ломать запрос
            # в лог пишем только тип исключения: текст может содержать комментарий
            logger.warning("Не удалось записать оценку в Langfuse: %s", type(exc).__name__)
