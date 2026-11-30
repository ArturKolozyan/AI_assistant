from app.domain.followups import split_followups


def test_split_followups_extracts_up_to_three_questions() -> None:
    body, questions = split_followups(
        "Нормально, спасибо!\n\n%%вопросы%%\n- Что посадить во дворе?\n"
        "2. Какие деревья переносят засуху?\nЧто можно вырастить дома?\nЕщё один лишний"
    )
    assert body == "Нормально, спасибо!"
    assert questions == [
        "Что посадить во дворе?",
        "Какие деревья переносят засуху?",
        "Что можно вырастить дома?",
    ]


def test_split_followups_without_block_keeps_text() -> None:
    body, questions = split_followups("Просто ответ без кнопок.")
    assert body == "Просто ответ без кнопок."
    assert questions == []


def test_split_followups_empty() -> None:
    assert split_followups("   ") == ("", [])
