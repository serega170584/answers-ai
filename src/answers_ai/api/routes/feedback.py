from typing import Annotated

from fastapi import APIRouter, Depends

from answers_ai.api.dependencies import get_submit_feedback, get_user_id
from answers_ai.api.schemas import FeedbackRequest, FeedbackResponse
from answers_ai.application.submit_feedback import SubmitFeedback

router = APIRouter(prefix="/v1")


@router.post("/feedback", response_model=FeedbackResponse, status_code=202)
async def feedback(
    body: FeedbackRequest,
    user_id: Annotated[str, Depends(get_user_id)],
    use_case: Annotated[SubmitFeedback, Depends(get_submit_feedback)],
) -> FeedbackResponse:
    # 202: оценка уходит в Langfuse асинхронно, через буфер SDK
    use_case.execute(
        trace_id=body.trace_id,
        user_id=user_id,
        helpful=body.value == 1,
        comment=body.comment,
    )
    return FeedbackResponse()
