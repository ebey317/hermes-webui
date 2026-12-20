"""The Common AI "digital relative" voice: off by default, on by a flag file,
carried to Sensei in front of the person's message, hidden again in the sidebar.

Oracle: the product rule that the voice never changes the owner's own chats
(flag off = message byte-identical) and that the person only ever sees their own
words on screen. No test touches the real home folder."""

import pytest

import api.sensei_adapter as adapter
import api.sensei_chat as sensei_chat

SOUL = "You are a digital relative.\nWarm first, then firm."


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, "_home_dir", lambda: tmp_path)
    return tmp_path


def _write_soul(home, text=SOUL):
    folder = home / ".master_ai_profiles" / "relative"
    folder.mkdir(parents=True)
    (folder / "soul.md").write_text(text, encoding="utf-8")


def _switch_on(home):
    (home / adapter.RELATIVE_SOUL_FLAG).write_text("")


def test_off_by_default_even_when_the_soul_file_exists(home):
    _write_soul(home)
    assert adapter.with_relative_soul("hello") == "hello"


def test_on_puts_the_soul_first_and_leaves_the_message_intact(home):
    _write_soul(home)
    _switch_on(home)
    out = adapter.with_relative_soul("I spent my paycheck again.")
    assert out.startswith("[COMMON AI VOICE:")
    assert "Warm first, then firm." in out
    assert out.endswith("]\n\nI spent my paycheck again.")


def test_on_without_a_soul_file_changes_nothing(home):
    _switch_on(home)
    assert adapter.with_relative_soul("hello") == "hello"


def test_an_empty_soul_file_changes_nothing(home):
    _write_soul(home, "  \n")
    _switch_on(home)
    assert adapter.with_relative_soul("hello") == "hello"


def test_a_huge_soul_is_cut_to_the_cap(home):
    _write_soul(home, "Q" * 10_000)
    _switch_on(home)
    out = adapter.with_relative_soul("hi")
    assert out.count("Q") == adapter.RELATIVE_SOUL_MAX_CHARS


def test_a_soul_with_the_safety_rules_fits_whole(home):
    # The voice plus the Truth and safety rules is about 5,000 characters; the
    # cap must not cut the end off (a cut soul would drop its last rules).
    _write_soul(home, "Z" * 5_100)
    _switch_on(home)
    assert adapter.with_relative_soul("hi").count("Z") == 5_100


def test_non_text_and_empty_messages_pass_through(home):
    _write_soul(home)
    _switch_on(home)
    assert adapter.with_relative_soul("") == ""
    assert adapter.with_relative_soul(None) is None


def test_the_sidebar_shows_only_the_persons_words(home):
    # A "]" inside the soul must not end the block early on screen.
    _write_soul(home, "Rule [one] and rule [two]. Be kind.")
    _switch_on(home)
    sent = adapter.with_relative_soul(adapter.with_app_note("what do I do about this letter"))
    saved = "[API REQUEST] source: webui\n[USER PROMPT]\n" + sent
    assert sensei_chat._api_ask(saved) == "what do I do about this letter"


def test_the_block_tells_the_model_this_is_a_conversation_not_a_file_task(home):
    # Intentional generated interface: the final text delivered to Sensei. The
    # behaviour it guards (no search of the host's folders for a customer's
    # letter) is checked live in the handoff, not here.
    _write_soul(home)
    _switch_on(home)
    out = adapter.with_relative_soul("I have a letter about a late fee")
    assert adapter.RELATIVE_CONVERSATION_RULE in out
    assert out.index(adapter.RELATIVE_CONVERSATION_RULE) < out.index("]\n\nI have a letter")
