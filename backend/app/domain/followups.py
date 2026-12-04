from __future__ import annotations

import re

FOLLOWUP_MARK = "%%вопросы%%"
MAX_FOLLOWUPS = 3
MAX_BUTTON_CHARS = 24

_PREFIX = re.compile(r"^(?:[-•*]|\d+[.)])\s*")
_DANGLING = frozenset(
    {
        "в",
        "во",
        "на",
        "с",
        "со",
        "к",
        "ко",
        "у",
        "о",
        "об",
        "от",
        "по",
        "из",
        "для",
        "и",
        "или",
        "а",
        "но",
    }
)


def fit_button_label(text: str) -> str:
    label = " ".join(text.split())
    if not label:
        return ""
    if len(label) <= MAX_BUTTON_CHARS:
        return label
    question = label.endswith("?")
    words = label.rstrip("?").split()
    kept: list[str] = []
    for word in words:
        trial = " ".join([*kept, word])
        if question:
            trial = f"{trial}?"
        if len(trial) <= MAX_BUTTON_CHARS:
            kept.append(word)
        else:
            break
    while kept and kept[-1].lower().rstrip(".,:;!") in _DANGLING:
        kept.pop()
    if not kept:
        base = label[: MAX_BUTTON_CHARS - (1 if question else 0)].rstrip(".,:;!-— ")
        return f"{base}?" if question else base
    result = " ".join(kept)
    if question and not result.endswith("?"):
        result = f"{result}?"
    return result


def split_followups(raw: str) -> tuple[str, list[str]]:
    text = raw.strip()
    if not text:
        return "", []
    index = text.rfind(FOLLOWUP_MARK)
    if index < 0:
        return text, []
    body = text[:index].strip()
    questions: list[str] = []
    for line in text[index + len(FOLLOWUP_MARK) :].splitlines():
        line = _PREFIX.sub("", line.strip()).strip()
        line = line.replace("**", "").replace("__", "").strip()
        if not line:
            continue
        label = fit_button_label(line)
        if not label:
            continue
        questions.append(label)
        if len(questions) == MAX_FOLLOWUPS:
            break
    return body, questions
