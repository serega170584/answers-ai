from collections.abc import Sequence

from answers_ai.domain.models import Document

MAX_DOCUMENTS = 3

DEFAULT_DOCUMENTS: tuple[Document, ...] = (
    Document(
        id="returns",
        title="Возврат товара",
        text="vozvrat tovara: do 14 dn s momenta pokupki, nuzhen chek; bez cheka - nelzya",
        keywords=("возврат", "вернуть"),
    ),
    Document(
        id="delivery",
        title="Доставка",
        text="dostavka po RF: 2-5 rab. dn.",
        keywords=("доставк",),
    ),
    Document(
        id="payment",
        title="Оплата",
        text="oplata: karta, SBP, nal pri poluchenii (kurier)",
        keywords=("оплат", "заплатить"),
    ),
)


class InMemoryRetriever:
    """Поиск по ключевым словам в документах, лежащих в памяти процесса."""

    def __init__(self, documents: Sequence[Document] = DEFAULT_DOCUMENTS) -> None:
        self._documents = tuple(documents)

    async def search(self, question: str) -> list[Document]:
        text = question.lower()
        matches = [
            doc
            for doc in self._documents
            if any(keyword.lower() in text for keyword in doc.keywords)
        ]
        return matches[:MAX_DOCUMENTS]
