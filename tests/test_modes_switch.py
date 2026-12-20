"""Real-code tests for the Plan / Review / Auto mode switch.

These exercise the shipped module (api.mode_state) rather than a copy of its
logic. Every read and write goes through the real filesystem path, with
MASTER_AI_MODE_FILE pointed at a tmp_path so the operator's real
~/.master_ai_mode is never touched by a test run.
"""

import importlib

import pytest


@pytest.fixture()
def mode_mod(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_AI_MODE_FILE", str(tmp_path / ".master_ai_mode"))
    monkeypatch.delenv("MASTER_AI_MODE", raising=False)
    mod = importlib.import_module("api.mode_state")
    return importlib.reload(mod)


def test_default_mode_is_auto(mode_mod):
    assert mode_mod.get_mode() == "auto"
    assert not mode_mod.mode_path().exists()


def test_set_mode_persists_plain_word(mode_mod):
    assert mode_mod.set_mode("plan") == "plan"
    assert mode_mod.mode_path().read_text(encoding="utf-8").strip() == "plan"
    assert mode_mod.get_mode() == "plan"


def test_set_mode_is_case_and_space_tolerant(mode_mod):
    assert mode_mod.set_mode("  REVIEW ") == "review"
    assert mode_mod.get_mode() == "review"


def test_set_mode_rejects_unknown_and_leaves_file_alone(mode_mod):
    mode_mod.set_mode("auto")
    before = mode_mod.mode_path().read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        mode_mod.set_mode("turbo")
    assert mode_mod.mode_path().read_text(encoding="utf-8") == before


def test_hand_edited_file_is_authoritative(mode_mod):
    mode_mod.mode_path().write_text("plan\n", encoding="utf-8")
    assert mode_mod.get_mode() == "plan"


def test_garbage_file_falls_back_to_default(mode_mod):
    mode_mod.mode_path().write_text("nonsense\n", encoding="utf-8")


def test_env_override_wins_over_file(mode_mod, monkeypatch):
    mode_mod.set_mode("plan")
    monkeypatch.setenv("MASTER_AI_MODE", "review")
    assert mode_mod.get_mode() == "review"


def test_payload_shape(mode_mod):
    mode_mod.set_mode("review")
    data = mode_mod.payload()
    assert data["mode"] == "review"
    assert list(data["modes"]) == ["plan", "review", "auto"]
    assert data["ok"] is True


def test_update_round_trip(mode_mod):
    assert mode_mod.update({"mode": "auto"})["mode"] == "auto"
    with pytest.raises(ValueError):
        mode_mod.update({"mode": None})


def test_redirected_home_still_uses_the_account_mode_file(tmp_path, monkeypatch):
    """2026-12-19: the WebUI service runs with HOME set to its own app
    folder; the mode must still live in the account home the CLI reads."""
    import pwd
    from types import SimpleNamespace

    from api import mode_state

    account = tmp_path / "account"
    account.mkdir()
    app_home = tmp_path / "app_home"
    app_home.mkdir()
    monkeypatch.delenv("MASTER_AI_MODE_FILE", raising=False)
    monkeypatch.delenv("MASTER_AI_MODE", raising=False)
    monkeypatch.setenv("HOME", str(app_home))
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: SimpleNamespace(pw_dir=str(account)))
    (account / ".master_ai_mode").write_text("review\n")  # what the CLI saved
    assert mode_state.get_mode() == "review"
    mode_state.set_mode("plan")
    assert (account / ".master_ai_mode").read_text().strip() == "plan"
    assert not (app_home / ".master_ai_mode").exists()
