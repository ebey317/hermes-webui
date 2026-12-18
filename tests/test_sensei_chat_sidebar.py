"""Read-only Sensei transcript discovery and sidebar integration."""

import os
from datetime import datetime

import pytest

import api.routes as routes
import api.sensei_chat as sensei_chat


@pytest.fixture(autouse=True)
def _clear_sensei_chat_cache():
    sensei_chat._LIST_CACHE = None
    yield
    sensei_chat._LIST_CACHE = None


def _write_chat(path, body):
    path.write_text(body, encoding="utf-8")


def _transcript(stem, user_text, reply_text):
    timestamp = datetime.fromtimestamp(int(stem)).strftime("%Y-%m-%d %I:%M:%S %p")
    return (
        f"[{timestamp}] You: {user_text}\n"
        f"[{timestamp}] AI: {reply_text}\n"
    )


def test_list_reads_readonly_sensei_transcripts(tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    older = tmp_path / "1796500000.chat"
    newer = tmp_path / "1796600000.chat"
    _write_chat(older, _transcript(older.stem, "Older question", "Older answer"))
    _write_chat(newer, _transcript(newer.stem, "Newer question", "Newer answer"))
    # Deliberately invert mtimes: ordering must come from transcript times.
    now = 1800000000
    os.utime(older, (now + 500, now + 500))
    os.utime(newer, (now - 500, now - 500))

    rows = sensei_chat.list_sensei_chat_sessions()

    assert [row["title"] for row in rows] == ["Newer question", "Older question"]
    assert rows[0]["message_count"] == 2
    assert rows[0]["read_only"] is True
    assert rows[0]["is_sensei_chat"] is True
    assert rows[0]["is_cli_session"] is True
    assert rows[0]["source"] == "cli"
    assert rows[0]["source_label"] == "Sensei"
    assert rows[0]["updated_at"] == 1796600000.0


def test_read_returns_messages_and_rejects_unsafe_ids(tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    chat = tmp_path / "1796500000.chat"
    _write_chat(chat, _transcript(chat.stem, "What is 2+2?", "2 plus 2 equals 4."))

    row = sensei_chat.read_sensei_chat_session("sensei-chat-1796500000")

    assert row is not None
    assert row["read_only"] is True
    assert [message["content"] for message in row["messages"]] == [
        "What is 2+2?",
        "2 plus 2 equals 4.",
    ]
    assert sensei_chat.read_sensei_chat_session("sensei-chat-../../etc/passwd") is None


def test_sidebar_payload_keeps_sensei_rows_outside_cli_cap(monkeypatch, tmp_path):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    sensei_row = {
        "session_id": "sensei-chat-1796500000",
        "title": "Sensei transcript",
        "profile": "default",
        "updated_at": 1796600000.0,
        "last_message_at": 1796600000.0,
        "message_count": 3,
        "read_only": True,
        "is_sensei_chat": True,
        "is_cli_session": True,
        "source": "cli",
        "source_tag": "sensei_chat",
        "raw_source": "sensei_chat",
        "session_source": "cli",
        "source_label": "Sensei",
    }
    cli_rows = [
        {
            "session_id": f"cli-{index}",
            "title": f"CLI {index}",
            "profile": "default",
            "updated_at": 1796000000.0 + index,
            "last_message_at": 1796000000.0 + index,
            "message_count": 1,
            "source_tag": "cli",
            "is_cli_session": True,
        }
        for index in range(25)
    ]
    monkeypatch.setattr(routes, "all_sessions", lambda diag=None: [])
    monkeypatch.setattr(routes, "get_cli_sessions", lambda *args, **kwargs: cli_rows)
    monkeypatch.setattr(
        routes,
        "_reconcile_stale_stream_state_for_session_rows",
        lambda _sessions: False,
    )
    monkeypatch.setattr(routes, "agent_session_rows_existing", lambda ids, profile=None: frozenset())
    monkeypatch.setattr(routes, "prune_session_from_index", lambda sid: None)
    monkeypatch.setattr(
        sensei_chat,
        "list_sensei_chat_sessions",
        lambda: [sensei_row],
    )

    payload = routes._build_session_list_cache_payload(
        active_profile="default",
        all_profiles=False,
        show_cli_sessions=True,
        show_previous_messaging_sessions=False,
        show_cron_sessions=False,
        sidebar_source="cli",
    )

    assert sensei_row["session_id"] in {row["session_id"] for row in payload["sessions"]}
    expected_cli = min(25, routes.CLI_VISIBLE_SESSION_CAP)
    assert payload["cli_session_count"] == expected_cli + 1
    assert sum(1 for row in payload["sessions"] if not row.get("is_sensei_chat")) == expected_cli


def test_sidebar_webui_filter_excludes_sensei_rows(monkeypatch, tmp_path):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    sensei_row = {
        "session_id": "sensei-chat-1796500000",
        "title": "Sensei transcript",
        "profile": "default",
        "updated_at": 1796600000.0,
        "message_count": 3,
        "read_only": True,
        "is_sensei_chat": True,
        "is_cli_session": True,
        "source": "cli",
        "source_tag": "sensei_chat",
        "raw_source": "sensei_chat",
        "session_source": "cli",
        "source_label": "Sensei",
    }
    monkeypatch.setattr(routes, "all_sessions", lambda diag=None: [])
    monkeypatch.setattr(routes, "get_cli_sessions", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        routes,
        "_reconcile_stale_stream_state_for_session_rows",
        lambda _sessions: False,
    )
    monkeypatch.setattr(routes, "agent_session_rows_existing", lambda ids, profile=None: frozenset())
    monkeypatch.setattr(routes, "prune_session_from_index", lambda sid: None)
    monkeypatch.setattr(sensei_chat, "list_sensei_chat_sessions", lambda: [sensei_row])

    payload = routes._build_session_list_cache_payload(
        active_profile="default",
        all_profiles=False,
        show_cli_sessions=True,
        show_previous_messaging_sessions=False,
        show_cron_sessions=False,
        sidebar_source="webui",
    )

    assert "sensei-chat-1796500000" not in {row["session_id"] for row in payload["sessions"]}
    assert payload["webui_session_count"] == 0
    assert payload["cli_session_count"] == 1

def test_chat_dir_ignores_a_private_HOME_and_uses_the_real_home(monkeypatch, tmp_path):
    """The service runs with a private HOME; Sensei's chats live in the real one.
    Oracle: the system user database (pwd), independent of $HOME."""
    import os
    import pwd
    from pathlib import Path

    from api import sensei_chat

    monkeypatch.delenv(sensei_chat.SENSEI_CHAT_DIR_ENV, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "private-home"))
    expected = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".master_ai_chats"
    assert sensei_chat.chat_dir() == expected
    assert tmp_path not in sensei_chat.chat_dir().parents


def test_automated_test_chats_are_hidden_from_the_list_but_still_open(tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    real = tmp_path / "1796600000.chat"
    robot = tmp_path / "pupil_e2e-smoke-1796600001.chat"
    _write_chat(real, _transcript(real.stem, "Real question", "Real answer"))
    _write_chat(robot, _transcript("1796600001", "robot ping", "pong"))
    rows = sensei_chat.list_sensei_chat_sessions()
    assert [r["title"] for r in rows] == ["Real question"]
    opened = sensei_chat.read_sensei_chat_session("sensei-chat-pupil_e2e-smoke-1796600001")
    assert opened is not None and opened["messages"][0]["content"] == "robot ping"


def test_agent_api_requests_get_a_readable_title(tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    f = tmp_path / "1796600000.chat"
    _write_chat(f, _transcript(f.stem, "[API REQUEST] source: chrome_extension Branch B: you have BOTH lanes", "ok"))
    assert sensei_chat.list_sensei_chat_sessions()[0]["title"] == "Agent task (chrome_extension)"


@pytest.mark.parametrize("sid", [
    "sensei-chat-../../etc/passwd",
    "sensei-chat-a/b",
    "sensei-chat-..x",
    "sensei-chat-",
])
def test_unsafe_chat_ids_never_open(sid, tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    assert sensei_chat.read_sensei_chat_session(sid) is None


def test_api_request_title_is_the_real_ask_when_present(tmp_path, monkeypatch):
    monkeypatch.setenv(sensei_chat.SENSEI_CHAT_DIR_ENV, str(tmp_path))
    f = tmp_path / "1796600000.chat"
    body = "[API REQUEST] source: pupil lots of rules [USER PROMPT] what about my google skill? [Current task list - 5/5 done]"
    _write_chat(f, _transcript(f.stem, body, "ok"))
    assert sensei_chat.list_sensei_chat_sessions()[0]["title"] == "what about my google skill?"


def test_opened_chat_shows_only_the_persons_words_not_the_instruction_preface(tmp_path):
    from api.sensei_chat import _parse_chat

    chat = tmp_path / "1790000000.chat"
    chat.write_text(
        "[2026-12-18 01:08:00 PM] You: [API REQUEST] source: webui\n"
        "You are Sensei. Emit REMOTE_MCP with JSON... lots of internal rules.\n"
        "[USER PROMPT] Name one fruit. One word.\n"
        "[Current task list — 5/5 done] All tasks done.\n"
        "[2026-12-18 01:08:02 PM] AI: Apple.\n",
        encoding="utf-8",
    )
    msgs = _parse_chat(chat)
    assert msgs[0]["role"] == "user"
    assert msgs[0]["content"] == "Name one fruit. One word."
    assert msgs[1]["content"] == "Apple."


def test_plain_user_message_is_left_alone(tmp_path):
    from api.sensei_chat import _parse_chat

    chat = tmp_path / "1790000001.chat"
    chat.write_text("[2026-12-18 01:09:00 PM] You: hello there\n[2026-12-18 01:09:01 PM] AI: hi\n", encoding="utf-8")
    assert _parse_chat(chat)[0]["content"] == "hello there"
