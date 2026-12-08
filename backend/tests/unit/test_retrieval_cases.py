from app.infrastructure.retrieval import HybridRetriever


class _ZeroEmbedder:
    def embed_passages(self, texts):
        return [[0.0, 1.0] for _ in texts]

    def embed_query(self, text):
        return [0.0, 1.0]


def test_named_plant_questions_rank_expected_cards() -> None:
    documents = [
        (
            "plants/laurus.md",
            "Лавр благородный",
            "**Латынь:** Laurus nobilis\n**Полив:** умеренный полив лавра без застоя.",
        ),
        (
            "plants/oak.md",
            "Дуб пушистый",
            "**Латынь:** Quercus pubescens\n**Полив:** дуб поливают редко.",
        ),
        ("city.md", "Климат", "Норд-ост и морская соль в городе."),
    ]
    retriever = HybridRetriever(documents, _ZeroEmbedder())
    hits = retriever.search("Как поливать лавр дома?", [])
    assert hits
    assert hits[0][0] == "Лавр благородный"
    assert retriever.search("Привет", []) == []
