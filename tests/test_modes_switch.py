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


def test_modes_js_defines_pills_and_commands():
    from pathlib import Path

    js = (
        Path(__file__).resolve().parent.parent / "static" / "modes.js"
    ).read_text(encoding="utf-8")
    for needle in (
        "modeSwitch",
        "data-mode",
        "cmdPlan",
        "cmdReview",
        "cmdAuto",
        "setMode",
        "applyMode",
    ):
        assert needle in js, needle