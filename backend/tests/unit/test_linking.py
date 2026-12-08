from __future__ import annotations

from dataclasses import dataclass

from app.application.linking import LINK_FAIL, LINK_OK, handle_bot_started


@dataclass
class FakeAccounts:
    links: dict

    def upsert_link(self, chat_id, platform_user_id, grant_token, expires_in):
        self.links[chat_id] = {
            "user_id": platform_user_id,
            "grant": grant_token,
            "expires_in": expires_in,
        }


@dataclass
class FakeExchange:
    user_id: str = "42"
    username: str | None = "S0001"
    grant_token: str | None = "grant-1"
    expires_in: int | None = 2592000


class FakePlatform:
    enabled = True

    def __init__(self, result: FakeExchange | None) -> None:
        self._result = result
        self.codes: list[str] = []

    def exchange(self, code: str) -> FakeExchange | None:
        self.codes.append(code)
        return self._result


class FakeDeps:
    def __init__(self, platform: FakePlatform) -> None:
        self.accounts = FakeAccounts(links={})
        self.platform = platform
        self.sent: list[tuple[str, str]] = []
        self.answers: list[tuple] = []

    def send_text(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))

    def answer(self, chat_id: str, text: str, plant_id: str | None = None) -> None:
        self.answers.append((chat_id, text, plant_id))


def test_link_only_upserts_and_confirms() -> None:
    deps = FakeDeps(FakePlatform(FakeExchange()))
    handle_bot_started(deps, "c1", "link:CODE1")
    assert deps.platform.codes == ["CODE1"]
    assert deps.accounts.links["c1"]["user_id"] == "42"
    assert deps.answers == []
    assert deps.sent[0][1].startswith("Аккаунт S0001 связан")


def test_link_with_ask_answers_without_extra_ok() -> None:
    deps = FakeDeps(FakePlatform(FakeExchange()))
    handle_bot_started(deps, "c1", "link:CODE2:ask:7:Полив%3F")
    assert deps.platform.codes == ["CODE2"]
    assert deps.accounts.links["c1"]["grant"] == "grant-1"
    assert deps.answers == [("c1", "Полив?", "7")]
    assert all(LINK_OK not in text for _, text in deps.sent)


def test_relink_same_chat_overwrites() -> None:
    deps = FakeDeps(FakePlatform(FakeExchange(user_id="42", grant_token="g1")))
    handle_bot_started(deps, "c1", "link:A")
    deps.platform._result = FakeExchange(user_id="42", grant_token="g2", username=None)
    handle_bot_started(deps, "c1", "link:B")
    assert deps.accounts.links["c1"]["grant"] == "g2"
    assert deps.platform.codes == ["A", "B"]


def test_ask_after_failed_link_still_answers() -> None:
    deps = FakeDeps(FakePlatform(None))
    handle_bot_started(deps, "c1", "link:BAD:ask:1:Свет%3F")
    assert deps.sent[0][1] == LINK_FAIL
    assert deps.answers == [("c1", "Свет?", "1")]
