from answers_ai.domain.models import Document, Message

WITH_CONTEXT_SYSTEM = (
    "Ты ассистент службы поддержки. Отвечай только на основе приведённого контекста, "
    "кратко и на том же языке, на котором задан вопрос. "
    "Если в контексте нет ответа, прямо скажи, что информации нет.\n\n"
    "Контекст:\n{context}"
)

NO_CONTEXT_SYSTEM = (
    "Ты ассистент службы поддержки. В базе знаний нет информации по вопросу пользователя. "
    "Не выдумывай факты о компании, её условиях, ценах и сроках: скажи, что информации нет, "
    "и предложи уточнить вопрос. На общие вопросы, не связанные с фактами о компании, "
    "отвечай кратко и на том же языке, на котором задан вопрос."
)


def build_messages(question: str, documents: list[Document]) -> list[Message]:
    if documents:
        context = "\n\n".join(f"{doc.title}: {doc.text}" for doc in documents)
        system = WITH_CONTEXT_SYSTEM.format(context=context)
    else:
        system = NO_CONTEXT_SYSTEM
    return [
        Message(role="system", content=system),
        Message(role="user", content=question),
    ]
