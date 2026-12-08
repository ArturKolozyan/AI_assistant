from app.domain.catalog import PlantCatalog, build_plant_records, detect_aspects


def test_resolve_several_names() -> None:
    docs = [
        ("plants/a.md", "Инжир", "**Латынь:** Ficus carica\n**Полив:** мало\n"),
        ("plants/b.md", "Лавр", "**Латынь:** Laurus nobilis\n**Полив:** средне\n"),
        ("city.md", "Город", "Текст"),
    ]
    catalog = PlantCatalog(build_plant_records(docs))
    found = catalog.resolve_named("инжир и лавр у дома")
    assert [item.title for item in found] == ["Инжир", "Лавр"]


def test_detect_watering_aspect() -> None:
    assert "Полив" in detect_aspects("Как поливать тую в засуху?")


def test_filter_plan_without_names() -> None:
    docs = [
        (
            "plants/a.md",
            "Пицундская сосна",
            "**Латынь:** Pinus\n**Ветер и морская соль:** соль и море ок\n",
        ),
        (
            "plants/b.md",
            "Комнатный фикус",
            "**Латынь:** Ficus\n**Свет:** тень в комнате\n",
        ),
    ]
    catalog = PlantCatalog(build_plant_records(docs))
    plan = catalog.plan("что посадить у моря от соли")
    assert plan.mode == "filter"
    assert plan.plants[0].title == "Пицундская сосна"
