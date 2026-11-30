from app.domain.selection import (
    build_catalog,
    document_summary,
    parse_document_ids,
    select_documents,
)


def test_document_summary_uses_title_and_latin() -> None:
    body = (
        "# Робиния клейкая\n\n"
        "**Латынь:** Robinia pseudoacacia\n"
        "**Группа:** Деревья\n\n"
        "## В Новороссийске\n\n"
        "Можно сажать при подходящих условиях."
    )
    summary = document_summary("Робиния клейкая", body)
    assert summary.startswith("Робиния клейкая. Латынь: Robinia pseudoacacia.")
    assert "Можно сажать" in summary
    assert "**Латынь:**" not in summary


def test_build_catalog_lists_identifiers() -> None:
    catalog = build_catalog(
        [
            (
                "plants/robinia.md",
                "Робиния",
                "# Робиния\n\nИнвазионный вид.",
            ),
            ("city.md", "Климат", "# Климат\n\nНорд-ост и соль."),
        ]
    )
    assert "- plants/robinia.md: Робиния. Инвазионный вид." in catalog
    assert "- city.md: Климат. Норд-ост и соль." in catalog


def test_parse_document_ids_reads_json_array() -> None:
    known = {"plants/robinia.md", "limits.md", "city.md"}
    assert parse_document_ids(
        '["plants/robinia.md", "limits.md"]',
        known,
    ) == ["plants/robinia.md", "limits.md"]


def test_parse_document_ids_accepts_fenced_json_and_drops_unknown() -> None:
    known = {"plants/robinia.md"}
    raw = '```json\n["plants/robinia.md", "missing.md"]\n```'
    assert parse_document_ids(raw, known) == ["plants/robinia.md"]


def test_parse_document_ids_returns_empty_list() -> None:
    assert parse_document_ids("[]", {"city.md"}) == []


def test_parse_document_ids_rejects_invalid() -> None:
    known = {"city.md"}
    assert parse_document_ids("", known) is None
    assert parse_document_ids("нет текстов", known) is None
    assert parse_document_ids('"city.md"', known) is None
    assert parse_document_ids('{"city.md"}', known) is None


def test_parse_document_ids_caps_and_deduplicates() -> None:
    known = {f"doc-{index}.md" for index in range(8)}
    ids = [f"doc-{index}.md" for index in range(8)]
    ids.append("doc-1.md")
    found = parse_document_ids(str(ids).replace("'", '"'), known)
    assert found == [f"doc-{index}.md" for index in range(6)]


def test_select_documents_keeps_requested_order() -> None:
    documents = [
        ("city.md", "Климат", "Норд-ост."),
        ("plants/robinia.md", "Робиния", "Ограничения."),
        ("limits.md", "Ограничения", "ООПТ."),
    ]
    assert select_documents(
        documents,
        ["plants/robinia.md", "limits.md"],
    ) == [
        ("Робиния", "Ограничения."),
        ("Ограничения", "ООПТ."),
    ]
