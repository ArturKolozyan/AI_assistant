from pathlib import Path

from app.domain.search import pick_documents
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
    # path helper should point at the repository kb during tests
    assert (Path(knowledge_base_path()) / "city.md").is_file()
