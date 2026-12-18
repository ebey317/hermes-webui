"""The Memory panel must show and edit the same memory Sensei actually uses."""

from api import sensei_adapter as sa


def test_path_is_none_unless_sensei_is_the_chat_backend(monkeypatch):
    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    assert sa.sensei_memory_path() is None


def test_path_follows_the_override_when_sensei_is_active(monkeypatch, tmp_path):
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    monkeypatch.setenv("MASTER_AI_MEMORY_FILE", str(tmp_path / "mem"))
    assert sa.sensei_memory_path() == tmp_path / "mem"


def test_default_path_is_the_real_home_memory_file(monkeypatch):
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    monkeypatch.delenv("MASTER_AI_MEMORY_FILE", raising=False)
    assert sa.sensei_memory_path().name == ".master_ai_memory"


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
