from app.domain.retrieval import (
    build_search_query,
    content_tokens,
    cosine_similarity,
    is_weak_question,
    needs_dialog_context,
    ranked_identifiers,
    reciprocal_rank_fusion,
    select_top_documents,
    tokenize,
)
from app.infrastructure.retrieval import HybridRetriever, stem_tokens


class _FixedEmbedder:
    def __init__(self, passage_vectors: list[list[float]], query_vector: list[float]) -> None:
        self._passage_vectors = passage_vectors
        self._query_vector = query_vector
        self.queries: list[str] = []

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        assert len(texts) == len(self._passage_vectors)
        return self._passage_vectors

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._query_vector


def test_greeting_is_a_weak_question() -> None:
    assert is_weak_question("Привет")
    assert is_weak_question("как дела?")
    assert not is_weak_question("Как поливать инжир?")
    assert not is_weak_question("а как его поливать?")


def test_followup_uses_dialog_context_and_standalone_does_not() -> None:
    window = [
        {"role": "user", "text": "Расскажи про инжир."},
        {"role": "assistant", "text": "Инжир растёт на побережье."},
    ]
    assert needs_dialog_context("а как его поливать?")
    query = build_search_query("а как его поливать?", window)
    assert "инжир" in query.lower()
    assert query.endswith("а как его поливать?")
    assert build_search_query("Я хочу вырастить дерево", window) == "Я хочу вырастить дерево"


def test_reciprocal_rank_fusion_promotes_shared_ranks() -> None:
    fused = reciprocal_rank_fusion(
        [
            ["fig.md", "lemon.md", "oak.md"],
            ["lemon.md", "fig.md", "pine.md"],
        ]
    )
    assert fused[0] in {"fig.md", "lemon.md"}
    assert fused[1] in {"fig.md", "lemon.md"}
    assert "oak.md" in fused
    assert "pine.md" in fused


def test_ranked_identifiers_drop_zero_scores() -> None:
    assert ranked_identifiers(["a.md", "b.md"], [0.0, 2.4], limit=10) == ["b.md"]


def test_select_top_documents_keeps_requested_order() -> None:
    documents = [
        ("city.md", "Климат", "Норд-ост."),
        ("plants/robinia.md", "Робиния", "Ограничения."),
        ("limits.md", "Ограничения", "ООПТ."),
    ]
    assert select_top_documents(
        documents,
        ["plants/robinia.md", "limits.md", "missing.md"],
        limit=2,
    ) == [
        ("Робиния", "Ограничения."),
        ("Ограничения", "ООПТ."),
    ]


def test_stem_tokens_unify_russian_word_forms() -> None:
    left = set(stem_tokens(content_tokens(tokenize("инжира у моря"))))
    right = set(stem_tokens(content_tokens(tokenize("инжир у море"))))
    assert {"инжир", "море"} <= left
    assert {"инжир", "море"} <= right


def test_watering_word_forms_share_a_token() -> None:
    left = set(stem_tokens(content_tokens(tokenize("поливать инжир"))))
    right = set(stem_tokens(content_tokens(tokenize("полив инжира"))))
    assert "полив" in left
    assert "полив" in right
    assert "инжир" in left
    assert "инжир" in right


def test_hybrid_search_finds_named_plant_and_skips_greeting() -> None:
    documents = [
        ("plants/fig.md", "Инжир", "Ficus carica. Инжир поливают умеренно."),
        ("plants/oak.md", "Дуб", "Крупное дерево для двора."),
        ("city.md", "Город", "Новороссийск, ветер и соль у моря."),
    ]
    embedder = _FixedEmbedder(
        passage_vectors=[[1.0, 0.0], [0.0, 1.0], [0.2, 0.8]],
        query_vector=[1.0, 0.0],
    )
    retriever = HybridRetriever(documents, embedder)
    found = retriever.search("Как поливать инжир?", [])
    assert found
    assert found[0][0] == "Инжир"
    assert retriever.search("Привет", []) == []


def test_hybrid_followup_adds_window_words_to_the_query() -> None:
    documents = [
        ("plants/fig.md", "Инжир", "Ficus carica. Инжир поливают умеренно."),
        ("plants/oak.md", "Дуб", "Крупное дерево для двора."),
    ]
    embedder = _FixedEmbedder(
        passage_vectors=[[1.0, 0.0], [0.0, 1.0]],
        query_vector=[1.0, 0.0],
    )
    retriever = HybridRetriever(documents, embedder)
    window = [
        {"role": "user", "text": "Расскажи про инжир."},
        {"role": "assistant", "text": "Инжир растёт на побережье."},
    ]
    found = retriever.search("а как его поливать?", window)
    assert found[0][0] == "Инжир"
    # Named lookup goes through the plant catalog, not dense embed.


def test_cosine_similarity_is_stable() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert cosine_similarity([], [1.0]) == 0.0


def test_off_topic_without_word_overlap_returns_nothing() -> None:
    documents = [
        ("plants/fig.md", "Инжир", "Ficus carica. Инжир поливают умеренно."),
        (
            "plants/pear.md",
            "Груша кавказская",
            "Ценен цветением и кормовой функцией.",
        ),
    ]
    embedder = _FixedEmbedder(
        passage_vectors=[[1.0, 0.0], [0.0, 1.0]],
        query_vector=[0.0, 1.0],
    )
    retriever = HybridRetriever(documents, embedder)
    assert retriever.search("Напиши функцию на Python", []) == []


def test_title_match_outranks_a_side_mention() -> None:
    documents = [
        ("plants/fig.md", "Инжир", "**Латынь:** Ficus carica\nИнжир поливают умеренно."),
        (
            "plants/ficus.md",
            "Фикус Бенджамина",
            "Не путай этот фикус с инжиром. Фикус поливают осторожно.",
        ),
        ("watering.md", "Полив и вода", "Полив в засуху важен для молодых посадок."),
    ]
    embedder = _FixedEmbedder(
        passage_vectors=[[0.2, 0.2], [0.2, 0.2], [0.2, 0.2]],
        query_vector=[0.2, 0.2],
    )
    retriever = HybridRetriever(documents, embedder)
    found = retriever.search("Как поливать инжир?", [])
    assert found[0][0] == "Инжир"


def test_lookup_returns_all_named_plants() -> None:
    documents = [
        (
            "plants/fig.md",
            "Инжир",
            "**Латынь:** Ficus carica\n**Полив:** умеренно\n",
        ),
        (
            "plants/oak.md",
            "Дуб",
            "**Латынь:** Quercus\n**Полив:** редко\n",
        ),
        (
            "plants/pine.md",
            "Сосна пицундская",
            "**Латынь:** Pinus brutia\n**Полив:** мало\n",
        ),
    ]
    embedder = _FixedEmbedder(
        passage_vectors=[[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]],
        query_vector=[1.0, 0.0],
    )
    retriever = HybridRetriever(documents, embedder)
    found = retriever.search("Сравни полив инжира, дуба и сосны пицундской", [])
    titles = {title for title, _body in found}
    assert {"Инжир", "Дуб", "Сосна пицундская"} <= titles


def test_filter_returns_more_than_three_matches() -> None:
    documents = []
    vectors = []
    for i in range(6):
        documents.append(
            (
                f"plants/p{i}.md",
                f"Вид{i}",
                f"**Латынь:** Plantus {i}\n"
                f"**Ветер и морская соль:** устойчив к солёному ветру у моря\n"
                f"**Полив:** засуха ок\n",
            )
        )
        vectors.append([0.1, 0.1])
    embedder = _FixedEmbedder(passage_vectors=vectors, query_vector=[0.1, 0.1])
    retriever = HybridRetriever(documents, embedder)
    found = retriever.search("Что посадить у моря при солёном ветре?", [])
    assert len(found) >= 4
