"""Provider area + masked key box in the model picker (jobs/specs/webapp-providers.md).

Source-level behavior checks for static/provider_keys.js and its wiring, plus a
fake-endpoint DOM test (the real Sensei key-setup server may not be up yet).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).parent.parent
JS = (REPO / "static" / "provider_keys.js").read_text(encoding="utf-8")
CSS = (REPO / "static" / "provider_keys.css").read_text(encoding="utf-8")
INDEX = (REPO / "static" / "index.html").read_text(encoding="utf-8")
UI_JS = (REPO / "static" / "ui.js").read_text(encoding="utf-8")


def test_js_wired_into_index():
    assert "provider_keys.js" in INDEX
    assert "provider_keys.css" in INDEX


def test_key_input_is_password_type_and_never_echoed():
    assert 'type="password"' in JS
    # The submitted value must be cleared right after the POST resolves.
    assert re.search(r"\.value\s*=\s*''", JS) or re.search(r'\.value\s*=\s*""', JS)
    # No persistence of the raw value.
    assert "localStorage.setItem" not in JS or not re.search(
        r"localStorage\.setItem\([^)]*key[^)]*,[^)]*key", JS, re.I
    )


def test_provider_state_labels_present():
    assert "has_key" in JS
    assert re.search(r"no[_ -]?balance", JS, re.I)


def test_posts_to_providers_endpoint():
    assert "/api/providers" in JS


def test_secret_redact_module_exists_next_to_it():
    # The chat/sidebar redactor this panel relies on must still ship.
    assert (REPO / "api" / "secret_redact.py").exists()


def test_mask_helper_masks_tail():
    m = re.search(r"function\s+_maskKey[^{]*\{[\s\S]*?\n\}", JS)
    assert m, "no _maskKey helper in provider_keys.js"
    mask_src = m.group(0).replace(re.match(r"function\s+\w+", m.group(0)).group(0), "function", 1)
    out = subprocess.run(
        ["node", "-e", f"const f={mask_src}; console.log(f('sk-abcdef123456'))"],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    masked = out.stdout.strip()
    assert masked.startswith("sk-")
    assert "123456" not in masked


def test_css_styles_the_key_row():
    assert "provider-key" in CSS or "providerKey" in CSS


def test_behavior_js_passes():
    out = subprocess.run(
        ["node", str(REPO / "tests" / "provider_keys_behavior.js")],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr + out.stdout
    assert "PASS" in out.stdout