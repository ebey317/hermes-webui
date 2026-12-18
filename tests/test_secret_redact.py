"""Keys must never be shown back in a reply or in the Sensei chat sidebar."""

from pathlib import Path

from api.secret_redact import HIDDEN, redact_secrets
from api.sensei_adapter import clean_sensei_reply, clean_sensei_reply_chunk
from api import sensei_chat

# Fake keys assembled from parts so no real-looking secret sits in the repo.
SK = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0u1V2w3"
TP = "tp-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2Ji1Hg0Fe9Dc8Ba"
GOOGLE = "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q"


def test_prefixed_keys_are_hidden_in_prose():
    for key in (SK, TP, GOOGLE):
        out = redact_secrets(f"here you go {key} done")
        assert key not in out and HIDDEN in out


def test_name_equals_value_hides_only_the_value():
    out = redact_secrets(f'export MIMO_API_KEY="{SK}"\nPATH=/usr/bin')
    assert SK not in out
    assert "MIMO_API_KEY" in out  # the name stays so the reader knows what was hidden
    assert "PATH=/usr/bin" in out


def test_ordinary_words_and_short_values_are_untouched():
    text = "A task-based skill-set. Put the key in the keychain. TOKEN: abc. sk-short"
    assert redact_secrets(text) == text


def test_running_twice_changes_nothing_more():
    once = redact_secrets(f"API_KEY={SK}")
    assert redact_secrets(once) == once


def test_non_text_passes_through():
    assert redact_secrets(None) is None
    assert redact_secrets("") == ""
    assert redact_secrets(7) == 7


def test_reply_cleaners_hide_keys():
    reply = f"Done. Use export MIMO_API_KEY={SK} in your shell, or {TP}."
    for out in (clean_sensei_reply(reply), clean_sensei_reply_chunk(reply)):
        assert SK not in out and TP not in out


def test_sidebar_chat_view_hides_keys_in_both_speakers(tmp_path: Path):
    chat = tmp_path / "1797615369.chat"
    chat.write_text(
        f"[2026-12-18 04:57 PM] You: my key is {SK}\n"
        f"[2026-12-18 04:57 PM] AI: ok\nexport MIMO_API_KEY=\"{SK}\"\n",
        encoding="utf-8",
    )
    shown = " ".join(m["content"] for m in sensei_chat._parse_chat(chat))
    assert SK not in shown and HIDDEN in shown
