from typing import Annotated

from fastapi import APIRouter, Depends

from answers_ai.api.dependencies import get_answer_question, get_user_id
from answers_ai.api.schemas import AnswerRequest, AnswerResponse
from answers_ai.application.answer_question import AnswerQuestion

router = APIRouter(prefix="/v1")


@router.post("/answer", response_model=AnswerResponse)
async def answer(
    body: AnswerRequest,
    user_id: Annotated[str, Depends(get_user_id)],
    use_case: Annotated[AnswerQuestion, Depends(get_answer_question)],
) -> AnswerResponse:
    result = await use_case.execute(body.question, user_id)
    return AnswerResponse(answer=result.text, trace_id=result.trace_id)
