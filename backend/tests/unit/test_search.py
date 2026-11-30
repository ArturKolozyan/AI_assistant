from pathlib import Path

from app.domain.search import (
    build_search_query,
    is_follow_up,
    pick_documents,
    stem,
)
from app.infrastructure.knowledge import knowledge_base_path, load_documents


def test_picks_relevant_document() -> None:
    documents = [
        ("city.md", "Климат Новороссийска", "Норд-ост, засушливое лето, соль."),
        ("plants/robinia.md", "Робиния ложноакация", "Инвазионный вид, ограничения по посадке."),
        ("plants/laurus.md", "Лавр благородный", "Вечнозелёный кустарник, полив умеренный."),
    ]
    found = pick_documents("как поливать лавр?", documents)
    assert found
    assert found[0][0] == "Лавр благородный"


def test_repo_kb_finds_known_plant() -> None:
    documents = load_documents(knowledge_base_path())
    assert documents
    found = pick_documents("робиния псевдоакация можно ли сажать", documents)
    titles = " ".join(title.lower() for title, _ in found)
    assert "робиния" in titles
    assert "робиния" in found[0][0].lower()
    assert (Path(knowledge_base_path()) / "city.md").is_file()


def test_stem_shares_tree_forms() -> None:
    assert stem("дерево") == stem("деревья") == stem("деревьев") == "дерев"
    assert stem("южный") == stem("южном")
    assert stem("районе") == stem("район")
    assert stem("поливать") == stem("полив") == "полив"


def test_greeting_does_not_pick_documents() -> None:
    documents = load_documents(knowledge_base_path())
    assert pick_documents("Привет, кто ты", documents) == []


def test_spruce_is_not_confused_with_other_plants() -> None:
    documents = load_documents(knowledge_base_path())
    titles = " ".join(title.lower() for title, _ in pick_documents("ель", documents))
    assert "метельчат" not in titles
    assert "можжевельник" not in titles


def test_laurel_does_not_match_cherry_laurel() -> None:
    documents = [
        (
            "plants/035-prunus-laurocerasus.md",
            "Лавровишня лекарственная",
            "Вечнозелёный кустарник.",
        ),
        ("plants/laurus.md", "Лавр благородный", "Полив умеренный."),
    ]
    found = pick_documents("как поливать лавр дома", documents)
    assert found[0][0] == "Лавр благородный"
    real = load_documents(knowledge_base_path())
    titles = [title.lower() for title, _ in pick_documents("как поливать лавр дома", real)]
    assert all("лавровишн" not in title for title in titles)


def test_tree_query_finds_tree_cards() -> None:
    documents = load_documents(knowledge_base_path())
    found = pick_documents("Я хочу вырастить дерево", documents)
    assert found
    blob = " ".join((title + " " + body).lower() for title, body in found)
    assert "дерев" in blob


def test_standalone_question_ignores_previous_topic() -> None:
    window = [
        {"role": "user", "text": "Я хочу кактус"},
        {"role": "assistant", "text": "В базе нет карточки кактуса."},
    ]
    assert not is_follow_up("Я хочу вырастить дерево")
    assert build_search_query("Я хочу вырастить дерево", window) == "Я хочу вырастить дерево"


def test_follow_up_includes_recent_window() -> None:
    window = [
        {"role": "user", "text": "Расскажи про лавр."},
        {"role": "assistant", "text": "Лавр хорошо растёт в кадке."},
    ]
    assert is_follow_up("а как его поливать?")
    query = build_search_query("а как его поливать?", window)
    assert "лавр" in query.lower()
    assert "поливать" in query.lower()


def test_technical_question_finds_nothing() -> None:
    documents = load_documents(knowledge_base_path())
    assert pick_documents("Напиши функцию на Python", documents) == []
