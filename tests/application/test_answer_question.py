import pytest

from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.domain.models import Completion, Document, Message

DOC = Document(
    id="delivery",
    title="Доставка",
    text="Доставка занимает 2-5 рабочих дней.",
    keywords=("доставка",),
)


class FakeRetriever:
    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents
        self.questions: list[str] = []

    async def search(self, question: str) -> list[Document]:
        self.questions.append(question)
        return self._documents


class FakeLLM:
    def __init__(self, text: str = "ответ модели", error: Exception | None = None) -> None:
        self._text = text
        self._error = error
        self.calls: list[list[Message]] = []

    async def complete(self, messages: list[Message]) -> Completion:
        self.calls.append(messages)
        if self._error:
            raise self._error
        return Completion(text=self._text, model="fake")


async def test_with_context_passes_documents_to_model():
    retriever, llm = FakeRetriever([DOC]), FakeLLM("Доставка 2-5 дней")

    answer = await AnswerQuestion(retriever, llm).execute("Сколько доставка?", "u1")

    assert retriever.questions == ["Сколько доставка?"]
    assert len(llm.calls) == 1
    assert DOC.text in llm.calls[0][0].content
    assert answer.text == "Доставка 2-5 дней"
    assert answer.context_found is True


async def test_without_context_still_calls_model_with_no_context_prompt():
    retriever, llm = FakeRetriever([]), FakeLLM("Информации нет")

    answer = await AnswerQuestion(retriever, llm).execute("Какая погода?", "u1")

    assert len(llm.calls) == 1
    assert "нет информации" in llm.calls[0][0].content
    assert answer.text == "Информации нет"
    assert answer.context_found is False


async def test_question_is_sent_only_as_user_message():
    llm = FakeLLM()

    await AnswerQuestion(FakeRetriever([DOC]), llm).execute("мой-вопрос", "u1")

    system, user = llm.calls[0]
    assert user.role == "user" and user.content == "мой-вопрос"
    assert "мой-вопрос" not in system.content


async def test_model_error_is_propagated():
    llm = FakeLLM(error=RuntimeError("model down"))

    with pytest.raises(RuntimeError, match="model down"):
        await AnswerQuestion(FakeRetriever([DOC]), llm).execute("вопрос", "u1")


async def test_trace_id_is_none_when_tracing_is_disabled():
    answer = await AnswerQuestion(FakeRetriever([]), FakeLLM()).execute("вопрос", "u1")

    assert answer.trace_id is None
