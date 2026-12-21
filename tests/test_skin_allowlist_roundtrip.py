"""Regression test for skin selection round-trip.

Issue: the client exposes 22 skins in static/boot.js, but the server
allowlist _SETTINGS_SKIN_VALUES in api/config.py only knew 17. Skins
not on the allowlist (github, codex, terracotta, hepburn, neon) were
silently rewritten to "default" on save, so users could not change to
them.

This test imports the same normalization routine the server uses and
verifies every client skin round-trips through it unchanged.
"""
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PY = ROOT / "api" / "config.py"
BOOT_JS = ROOT / "static" / "boot.js"


def _extract_skins_from_boot_js() -> set[str]:
    text = BOOT_JS.read_text(encoding="utf-8")
    match = re.search(r"const _SKINS=\[(.*?)\];", text, re.DOTALL)
    assert match, "could not find _SKINS array in boot.js"
    body = match.group(1)
    keys = set()
    # Each entry is like {name:'Terracotta', colors:[...]} or
    # {name:'Neon Soft', value:'neon-soft', colors:[...]}
    for name in re.findall(r"name:\s*'([^']+)'", body):
        keys.add(name.lower().replace(" ", "-"))
    for value in re.findall(r"value:\s*'([^']+)'", body):
        keys.add(value.lower().strip())
    return keys


def _extract_skins_from_config() -> set[str]:
    text = CONFIG_PY.read_text(encoding="utf-8")
    match = re.search(
        r"_SETTINGS_SKIN_VALUES\s*=\s*\{(.*?)\}", text, re.DOTALL
    )
    assert match, "could not find _SETTINGS_SKIN_VALUES in config.py"
    return {m.group(1).strip().strip('"').strip("'") for m in re.finditer(
        r"['\"]([^'\"]+)['\"]\s*,", match.group(1)
    )}


def test_client_and_server_skin_allowlists_match():
    client_skins = _extract_skins_from_boot_js()
    server_skins = _extract_skins_from_config()
    missing = client_skins - server_skins
    assert not missing, f"server missing skins: {sorted(missing)}"


def test_every_client_skin_round_trips():
    sys.path.insert(0, str(ROOT))
    from api.config import _normalize_appearance

    for skin in _extract_skins_from_boot_js():
        theme, out_skin = _normalize_appearance("dark", skin)
        assert theme == "dark"
        assert out_skin == skin, (
            f"skin '{skin}' was rewritten to '{out_skin}'"
        )


def test_settings_save_and_load_persists_new_skin():
    sys.path.insert(0, str(ROOT))
    import api.config as config

    tmp = Path(tempfile.mkdtemp(prefix="skin-roundtrip-"))
    original = config.SETTINGS_FILE
    try:
        config.SETTINGS_FILE = tmp / "settings.json"
        for skin in ("codex", "neon", "terracotta", "hepburn", "github"):
            config.save_settings({"skin": skin, "theme": "dark"})
            loaded = config.load_settings()
            assert loaded["skin"] == skin, (
                f"saved skin '{skin}' came back as '{loaded['skin']}'"
            )
            persisted = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
            assert persisted.get("skin") == skin, (
                f"persisted settings.json skin mismatch for '{skin}'"
            )
    finally:
        config.SETTINGS_FILE = original
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_client_and_server_skin_allowlists_match()
    test_every_client_skin_round_trips()
    test_settings_save_and_load_persists_new_skin()
    print("all skin round-trip checks passed")
