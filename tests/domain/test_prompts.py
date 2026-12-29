from answers_ai.domain.models import Document
from answers_ai.domain.prompts import NO_CONTEXT_SYSTEM, build_messages

DOC = Document(
    id="delivery",
    title="Доставка",
    text="Доставка занимает 2-5 рабочих дней.",
    keywords=("доставка",),
)


def test_with_context_puts_documents_into_system_message():
    messages = build_messages("Сколько идёт доставка?", [DOC])

    assert [m.role for m in messages] == ["system", "user"]
    assert DOC.text in messages[0].content
    assert "только на основе приведённого контекста" in messages[0].content


def test_without_context_uses_no_context_prompt():
    messages = build_messages("Сколько идёт доставка?", [])

    assert messages[0].content == NO_CONTEXT_SYSTEM
    assert "Не выдумывай факты" in messages[0].content


def test_prompts_differ_for_empty_and_non_empty_context():
    with_ctx = build_messages("вопрос", [DOC])[0].content
    without_ctx = build_messages("вопрос", [])[0].content

    assert with_ctx != without_ctx


def test_question_goes_only_into_user_role():
    question = "уникальная-строка-вопроса"

    for docs in ([DOC], []):
        messages = build_messages(question, docs)
        assert messages[1].role == "user"
        assert messages[1].content == question
        assert question not in messages[0].content


def test_braces_in_document_text_do_not_break_prompt():
    doc = Document(id="x", title="T", text="код {foo} и {0}", keywords=("x",))

    messages = build_messages("вопрос", [doc])

    assert "код {foo} и {0}" in messages[0].content
