from answers_ai.adapters.retriever_memory import MAX_DOCUMENTS, InMemoryRetriever
from answers_ai.domain.models import Document


async def test_finds_document_by_keyword():
    docs = await InMemoryRetriever().search("Сколько идёт доставка?")

    assert [d.id for d in docs] == ["delivery"]


async def test_matching_ignores_case():
    docs = await InMemoryRetriever().search("ДОСТАВКА в Москву")

    assert [d.id for d in docs] == ["delivery"]


async def test_returns_empty_list_when_nothing_matches():
    assert await InMemoryRetriever().search("Какая сегодня погода?") == []


async def test_returns_several_matches_in_declaration_order():
    docs = await InMemoryRetriever().search("Доставка и оплата, возможен ли возврат?")

    assert [d.id for d in docs] == ["returns", "delivery", "payment"]


async def test_limits_result_to_three_documents():
    many = [Document(id=f"d{i}", title=f"T{i}", text="x", keywords=("общее",)) for i in range(5)]

    docs = await InMemoryRetriever(many).search("общее слово")

    assert len(docs) == MAX_DOCUMENTS == 3
    assert [d.id for d in docs] == ["d0", "d1", "d2"]
