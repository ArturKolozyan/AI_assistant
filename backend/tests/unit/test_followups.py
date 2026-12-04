from app.domain.followups import MAX_BUTTON_CHARS, fit_button_label, split_followups


def test_split_followups_extracts_up_to_three_questions() -> None:
    body, questions = split_followups(
        "Нормально, спасибо!\n\n%%вопросы%%\n- Что посадить во дворе?\n"
        "2. Что сажать в засуху?\nЧто вырастить дома?\nЕщё один лишний"
    )
    assert body == "Нормально, спасибо!"
    assert questions == [
        "Что посадить во дворе?",
        "Что сажать в засуху?",
        "Что вырастить дома?",
    ]
    assert all(len(item) <= MAX_BUTTON_CHARS for item in questions)


def test_split_followups_shortens_long_questions() -> None:
    body, questions = split_followups(
        "Можно коротко.\n\n%%вопросы%%\n"
        "Какие деревья хорошо переносят засуху?\n"
        "Что посадить во дворе в Новороссийске?"
    )
    assert body == "Можно коротко."
    assert questions == [
        "Какие деревья хорошо?",
        "Что посадить во дворе?",
    ]
    assert all(len(item) <= MAX_BUTTON_CHARS for item in questions)


def test_fit_button_label_keeps_short_text() -> None:
    assert fit_button_label("Как поливать?") == "Как поливать?"


def test_fit_button_label_cuts_on_word_boundary() -> None:
    label = fit_button_label("Какие деревья хорошо переносят засуху?")
    assert label == "Какие деревья хорошо?"
    assert len(label) <= MAX_BUTTON_CHARS
    assert "?" in label


def test_split_followups_without_block_keeps_text() -> None:
    body, questions = split_followups("Просто ответ без кнопок.")
    assert body == "Просто ответ без кнопок."
    assert questions == []


def test_split_followups_empty() -> None:
    assert split_followups("   ") == ("", [])
