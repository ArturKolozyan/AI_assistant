from app.domain.evidence import compact_evidence, extract_passport_fields


def test_extracts_passport_fields_and_compacts() -> None:
    body = """# Лавр

**Латынь:** Laurus nobilis
**Полив:** Умеренно, без застоя.
**Особенности:**
Вечнозелёный кустарник.

## Ограничения

**Безопасность:** Не советовать у школы без проверки.
"""
    fields = dict(extract_passport_fields(body))
    assert fields["Латынь"] == "Laurus nobilis"
    assert "Умеренно" in fields["Полив"]
    assert "Вечнозелёный" in fields["Особенности"]
    pack = compact_evidence("Лавр благородный", body, limit=500)
    assert pack.startswith("## Лавр благородный")
    assert "**Полив:**" not in pack
    assert "Полив: Умеренно" in pack
    assert len(pack) <= 500


def test_thematic_doc_falls_back_to_clipped_body() -> None:
    body = "Первая строка.\n\nВторая строка про климат города."
    pack = compact_evidence("Климат", body, limit=40)
    assert pack.startswith("## Климат")
    assert len(pack) <= 40
