"""Hide API keys and passwords before they reach the screen or a saved chat view.

A key pasted into (or printed by) a chat must never be shown back to the person
in a page that others could glance at, nor kept readable in the chat sidebar.
Kept deliberately conservative: only well-known key shapes and ``NAME_KEY=value``
assignments are hidden, so ordinary words are never touched.
"""

from __future__ import annotations

import re

HIDDEN = "[key hidden]"

# Provider-style keys: a known prefix, a dash or underscore, then a long run of key characters.
_PREFIXED_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk|tp|gsk|xai|hf|ghp|gho|nvapi|pplx|oc|rk|pk)[-_][A-Za-z0-9][A-Za-z0-9._-]{15,}"
)
# Google-style keys.
_GOOGLE_KEY_RE = re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{30,}")
# NAME=value or NAME: value where NAME says it is a secret.
_ASSIGNED_SECRET_RE = re.compile(
    r"(?i)(\b[A-Z0-9_]*(?:API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD)[A-Z0-9_]*\b\s*[=:]\s*[\"']?)"
    r"(?!\[key hidden\])([^\s\"']{8,})"
)


def redact_secrets(text):
    """Return ``text`` with keys and secret assignments replaced by a short notice.

    Never raises; anything that is not a non-empty string passes through unchanged.
    Running it twice gives the same result.
    """
    if not isinstance(text, str) or not text:
        return text
    out = _ASSIGNED_SECRET_RE.sub(lambda m: m.group(1) + HIDDEN, text)
    out = _PREFIXED_KEY_RE.sub(HIDDEN, out)
    return _GOOGLE_KEY_RE.sub(HIDDEN, out)
