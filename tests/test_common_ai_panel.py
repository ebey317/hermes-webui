"""Common AI panel: fork UI style, text-only rendering, phone-safe controls."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "static/index.html").read_text(encoding="utf-8")
JS = (ROOT / "static/common_ai.js").read_text(encoding="utf-8")
CSS = (ROOT / "static/style.css").read_text(encoding="utf-8")
I18N = (ROOT / "static/i18n.js").read_text(encoding="utf-8")
PANELS = (ROOT / "static/panels.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
requires_node = pytest.mark.skipif(NODE is None, reason="node not on PATH")


def test_nav_and_panel_follow_fork_conventions():
    assert INDEX.count('data-panel="common-ai"') >= 2  # rail + mobile drawer
    assert 'id="panelCommonAi"' in INDEX
    assert 'class="panel-view" id="panelCommonAi"' in INDEX
    for mode in ("status", "audit", "email", "intake", "log"):
        assert f'data-cai-mode="{mode}"' in INDEX
    for ident in ("commonAiInputs", "commonAiRunBtn", "commonAiResult", "commonAiSessions"):
        assert f'id="{ident}"' in INDEX
    assert "'common-ai'" in PANELS  # MAIN_VIEW_PANELS and lazy-load hook


def test_mode_buttons_use_plain_i18n_labels_and_keep_mode_values():
    labels = {
        "status": ("Status", "status"),
        "audit": ("Check-up", "audit"),
        "email": ("Email", "email"),
        "intake": ("Set up", "intake"),
        "log": ("Add an application", "log"),
    }
    for mode, (label, value) in labels.items():
        button = re.search(
            r'<button[^>]*data-cai-mode="' + mode + r'"[^>]*>([^<]*)</button>', INDEX)
        assert button, f"missing {mode} mode button"
        assert button.group(1) == label
        assert f'data-cai-mode="{value}"' in button.group(0)
        assert f'data-i18n="common_ai_mode_{mode}"' in button.group(0)
        assert f"common_ai_mode_{mode}: '{label}'" in I18N


def test_js_never_uses_innerhtml_for_server_strings():
    assert "innerHTML" not in JS
    assert "textContent" in JS
    for field in ("interrupt_reason", "artifact", "session_id", "current_step"):
        assert field in JS
    assert "createElement" in JS


def test_double_click_guard_and_gate_buttons():
    assert "if (state.busy) return" in JS
    assert JS.count("if (state.busy) return") >= 2
    for decision in ("approve", "decline"):
        assert f"'{decision}'" in JS
    assert "aria-busy" in JS
    assert "common-ai-busy" in INDEX


def test_plain_errors_and_expired_session_handling():
    for status in ("404", "409"):
        assert status in JS
    for key in ("common_ai_expired", "common_ai_finished", "common_ai_network_error"):
        assert f"{key}:" in I18N
        assert key in JS
    assert JS.count("state.sessionId = ''") >= 2


def test_phone_layout_and_touch_targets():
    assert ".common-ai-wrap{display:flex;flex-direction:column" in CSS
    assert "@media (max-width:860px)" in CSS
    assert ".common-ai-mode,.common-ai-gate-btn" in CSS
    assert "min-height:44px" in CSS
    assert "font-size:16px" in CSS


@requires_node
def test_every_data_panel_key_resolves_to_a_real_panel_id():
    """Run the real _panelId() derivation from panels.js against index.html."""
    source = (ROOT / "static/panels.js").read_text(encoding="utf-8")
    match = re.search(r"function _panelId\(name\) \{[\s\S]*?\n\}", source)
    assert match, "_panelId() must be the single panel-id derivation"
    fn = match.group(0)
    assert source.count("$(_panelId(") >= 2, "both panel-selection paths must use it"
    names = sorted({v for v in re.findall(r'data-panel="([^"]+)"', INDEX)
                    if v and "+" not in v and "'" not in v})
    assert "common-ai" in names
    for name in names:
        done = subprocess.run([NODE, "-e", fn + "; console.log(_panelId(process.argv[1]))", name],
                              capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[:300]
        panel_id = done.stdout.strip()
        assert f'id="{panel_id}"' in INDEX, f"{name} -> {panel_id} has no matching element"


@requires_node
def test_common_ai_script_parses():
    script = ROOT / "static/common_ai.js"
    done = subprocess.run([NODE, "--check", str(script)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[:600]


@requires_node
def test_every_inline_script_still_parses(tmp_path):
    blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", INDEX, re.S)
    assert blocks
    for i, body in enumerate(blocks):
        path = tmp_path / f"inline_{i}.js"
        path.write_text(body, encoding="utf-8")
        done = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True)
        assert done.returncode == 0, f"inline block {i}: {done.stderr[:400]}"
