"""The Memory panel must show and edit the same memory Sensei actually uses."""

from api import sensei_adapter as sa


def test_path_is_none_unless_sensei_is_the_chat_backend(monkeypatch):
    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    assert sa.sensei_memory_path() is None


def test_path_follows_the_override_when_sensei_is_active(monkeypatch, tmp_path):
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    monkeypatch.setenv("MASTER_AI_MEMORY_FILE", str(tmp_path / "mem"))
    assert sa.sensei_memory_path() == tmp_path / "mem"


def _fake_home(monkeypatch, tmp_path):
    import pwd
    from types import SimpleNamespace

    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    monkeypatch.delenv("MASTER_AI_MEMORY_FILE", raising=False)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_dir=str(tmp_path)))


def test_without_a_profile_it_uses_the_legacy_memory_file(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    assert sa.sensei_memory_path() == tmp_path / ".master_ai_memory"


def test_the_sticky_profile_owns_its_own_memory_file(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    (tmp_path / ".master_ai_profiles" / "default").mkdir(parents=True)
    (tmp_path / ".master_ai_active_profile").write_text("default")
    assert sa.sensei_memory_path() == tmp_path / ".master_ai_profiles" / "default" / "memory"


def test_a_stale_profile_pointer_falls_back_to_legacy(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    (tmp_path / ".master_ai_active_profile").write_text("deleted-profile")
    assert sa.sensei_memory_path() == tmp_path / ".master_ai_memory"


def test_write_replaces_content_and_keeps_a_backup_of_the_old_facts(tmp_path):
    mem = tmp_path / ".master_ai_memory"
    mem.write_text("fact one\nfact two\n", encoding="utf-8")
    sa.write_sensei_memory(mem, "fact one\nfact two\nfact three\n")
    assert mem.read_text(encoding="utf-8").splitlines() == ["fact one", "fact two", "fact three"]
    backups = list(tmp_path.glob(".master_ai_memory.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "fact one\nfact two\n"
    assert not list(tmp_path.glob("*.tmp"))


def test_write_creates_the_file_when_there_is_none_yet(tmp_path):
    mem = tmp_path / ".master_ai_memory"
    sa.write_sensei_memory(mem, "first fact\n")
    assert mem.read_text(encoding="utf-8") == "first fact\n"
    assert not list(tmp_path.glob(".master_ai_memory.bak.*"))


# ── Agent Soul / User Profile panels (2026-12-19) ───────────────────────────
# Sensei reads soul.md and user.md (beside its memory file) every turn; the
# panels must show and edit those, not Hermes' SOUL.md / USER.md.


def test_soul_and_user_paths_are_none_without_the_sensei_backend(monkeypatch):
    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    assert sa.sensei_soul_path() is None
    assert sa.sensei_user_path() is None


def test_soul_and_user_live_in_the_sticky_profile_folder(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    (tmp_path / ".master_ai_profiles" / "default").mkdir(parents=True)
    (tmp_path / ".master_ai_active_profile").write_text("default")
    prof = tmp_path / ".master_ai_profiles" / "default"
    assert sa.sensei_soul_path() == prof / "soul.md"
    assert sa.sensei_user_path() == prof / "user.md"


def test_soul_and_user_fall_back_to_the_legacy_files(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    assert sa.sensei_soul_path() == tmp_path / ".master_ai_soul.md"
    assert sa.sensei_user_path() == tmp_path / ".master_ai_user.md"


def test_memory_override_does_not_move_soul_or_user(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    monkeypatch.setenv("MASTER_AI_MEMORY_FILE", str(tmp_path / "elsewhere" / "mem"))
    assert sa.sensei_soul_path() == tmp_path / ".master_ai_soul.md"


def _handler():
    import io
    from unittest.mock import MagicMock

    h = MagicMock()
    h.wfile = io.BytesIO()
    h.send_response = lambda status: setattr(h, "status", status)
    h.send_header = lambda k, v: None
    return h


def _body(h):
    import json

    return json.loads(h.wfile.getvalue().decode("utf-8"))


def test_soul_panel_saves_to_sensei_and_reads_it_back(monkeypatch, tmp_path):
    from api import routes

    _fake_home(monkeypatch, tmp_path)
    prof = tmp_path / ".master_ai_profiles" / "default"
    prof.mkdir(parents=True)
    (tmp_path / ".master_ai_active_profile").write_text("default")
    hermes_home = tmp_path / "hermes_home"
    (hermes_home / "memories").mkdir(parents=True)
    (hermes_home / "SOUL.md").write_text("HERMES SOUL, not Sensei's", encoding="utf-8")
    monkeypatch.setattr("api.profiles.get_active_hermes_home", lambda: hermes_home)
    monkeypatch.setattr(routes, "get_config_snapshot", lambda: {})

    for content in ("Speak plainly.\n", "Speak plainly. Be kind.\n"):
        h = _handler()
        routes._handle_memory_write(h, {"section": "soul", "content": content})
        assert _body(h)["path"] == str(prof / "soul.md")
    h = _handler()
    routes._handle_memory_write(h, {"section": "user", "content": "Works in ET.\n"})
    assert _body(h)["path"] == str(prof / "user.md")

    assert (prof / "soul.md").read_text(encoding="utf-8") == "Speak plainly. Be kind.\n"
    assert len(list(prof.glob("soul.md.bak.*"))) == 1  # the earlier version kept
    assert (hermes_home / "SOUL.md").read_text(encoding="utf-8") == "HERMES SOUL, not Sensei's"
    assert not (hermes_home / "memories" / "USER.md").exists()

    h = _handler()
    routes._handle_memory_read(h)
    body = _body(h)
    assert body["soul"] == "Speak plainly. Be kind.\n"
    assert body["soul_path"] == str(prof / "soul.md")
    assert body["user"] == "Works in ET.\n"
    assert body["user_path"] == str(prof / "user.md")


def test_hermes_backend_keeps_the_hermes_files(monkeypatch, tmp_path):
    from api import routes

    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    hermes_home = tmp_path / "hermes_home"
    (hermes_home / "memories").mkdir(parents=True)
    (hermes_home / "SOUL.md").write_text("hermes soul", encoding="utf-8")
    monkeypatch.setattr("api.profiles.get_active_hermes_home", lambda: hermes_home)
    monkeypatch.setattr(routes, "get_config_snapshot", lambda: {})
    h = _handler()
    routes._handle_memory_read(h)
    assert _body(h)["soul"] == "hermes soul"
    assert _body(h)["soul_path"] == str(hermes_home / "SOUL.md")
