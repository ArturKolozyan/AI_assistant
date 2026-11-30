from __future__ import annotations

import re

FOLLOWUP_MARK = "%%вопросы%%"
MAX_FOLLOWUPS = 3
MAX_BUTTON_CHARS = 128

_PREFIX = re.compile(r"^(?:[-•*]|\d+[.)])\s*")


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
        questions.append(line[:MAX_BUTTON_CHARS].rstrip())
        if len(questions) == MAX_FOLLOWUPS:
            break
    return body, questions
