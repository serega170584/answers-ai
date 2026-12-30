from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

MAX_QUESTION_LENGTH = 1000
MAX_COMMENT_LENGTH = 1000
TRACE_ID_PATTERN = r"^[0-9a-f]{32}$"  # так выглядит идентификатор трейса Langfuse


class AnswerRequest(BaseModel):
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH),
    ]


class AnswerResponse(BaseModel):
    answer: str
    trace_id: str | None


class FeedbackRequest(BaseModel):
    trace_id: Annotated[str, StringConstraints(pattern=TRACE_ID_PATTERN)]
    # 1 - ответ полезен, 0 - нет. strict: true, "1" и 1.0 не принимаются за целое число
    value: Annotated[int, Field(strict=True, ge=0, le=1)]
    comment: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_COMMENT_LENGTH)]
        | None
    ) = None

    @field_validator("comment")
    @classmethod
    def blank_comment_means_no_comment(cls, value: str | None) -> str | None:
        return value or None


class FeedbackResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
