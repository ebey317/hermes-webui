"""Plain-words plan letter for the web chat (box 6).

In Plan mode Sensei lists the steps it WOULD take as ``planned`` actions and
runs none of them. This turns those steps into a short letter to the user, in
the same fixed shape as the CLI's approved letter (who/what/where/why/how, then
"go ahead, change something, or stop?").

The letter is a VIEW of the real steps: it is built from the structured action
list itself, one numbered line per step, so a step cannot be dropped or
invented. Dangerous things (deleting, overwriting, the internet, sending
something outside this computer, spending money, logins and keys, installing,
restarting) are always spelled out. No code, no long paths and no keys ever
reach the letter; the technical text sits in ``details`` with keys still hidden.
"""

from __future__ import annotations

import os
import re

GREETING = "Dear Lijah,"
CLOSING = "Want me to go ahead, change something, or stop?"

_KEY_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{8,}|tp-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9]{16,}|"
    r"ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|xox[bp]-[A-Za-z0-9-]{10,}|"
    r"Bearer\s+[A-Za-z0-9._~+/=-]{12,}|"
    r"(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S+)",
    re.I,
)
_PATH_RE = re.compile(r"(?<![\w/])~?/(?:[^\s:`'\"<>]+/)+[^\s:`'\"<>]+")
_URL_RE = re.compile(r"https?://([^/\s'\"<>]+)", re.I)

_READ_ONLY = {
    "ls", "cat", "head", "tail", "grep", "rg", "find", "wc", "pwd", "echo", "date",
    "df", "du", "which", "ps", "stat", "file", "tree", "sort", "uniq", "diff",
}
_DELETE_RE = re.compile(r"(?:^|[\s;&|])(?:rm|rmdir|unlink|shred|trash(?:-put)?)\b")
_INSTALL_RE = re.compile(r"\b(?:pip3?|pipx|npm|yarn|apt(?:-get)?|brew|cargo)\s+(?:install|add)\b")
_RESTART_RE = re.compile(
    r"systemctl\s+(?:--user\s+)?(?:restart|stop|start|reload|enable|disable)|"
    r"\bservice\s+\S+\s+(?:restart|stop)|\breboot\b|\bshutdown\b|\bp?kill(?:all)?\b"
)
_NET_RE = re.compile(
    r"\b(?:curl|wget|ssh|scp|rsync|git\s+(?:push|pull|clone|fetch))\b|https?://", re.I
)
_KEYS_RE = re.compile(
    r"authorization|bearer|api[_-]?key|token|password|\.env\b|ssh-|\bgpg\b|keychain|\bsudo\b",
    re.I,
)
_WRITE_RE = re.compile(r"(?<![>\d&])>(?!>|\s*/dev/null|&)|\btee\b|\bsed\s+-i\b|\b(?:mv|cp)\b")
_MONEY_RE = re.compile(r"\b(?:buy|purchase|checkout|subscribe|order|pay(?:ment)?|invoice)\b", re.I)


def hide_keys(text: str) -> str:
    return _KEY_RE.sub("[hidden]", text or "")


def _short_paths(text: str) -> str:
    return _PATH_RE.sub(lambda m: os.path.basename(m.group(0).rstrip("/")) or m.group(0), text)


def _plain(text: str, limit: int = 200) -> str:
    """One short plain sentence: no code fences, no keys, no long paths."""
    text = (text or "").replace("```", " ").replace("`", "")
    text = _short_paths(hide_keys(text))
    text = " ".join(text.split())
    return text[: limit - 1].rstrip() + "…" if len(text) > limit else text


def _name(path: str) -> str:
    return os.path.basename((path or "").strip().rstrip("/")) or (path or "").strip()


def _last_arg(command: str) -> str:
    args = [a for a in command.replace(";", " ").split() if not a.startswith("-")]
    return _name(args[-1].strip("'\"")) if len(args) > 1 else ""


def _host(text: str) -> str:
    m = _URL_RE.search(text)
    return m.group(1) if m else "an outside computer"


def _plan_actions(actions) -> list[dict]:
    """Only steps Plan mode listed and did not run. Auto mode also says
    'planned' for work that is about to run, so the mode must be Plan."""
    return [
        a
        for a in (actions or [])
        if isinstance(a, dict)
        and a.get("status") == "planned"
        and a.get("mode_at_emission") == "plan"
        and not a.get("executed")
    ]


def _describe(action: dict) -> tuple[str, set[str], str]:
    """(plain sentence, risk flags, file or folder name touched)."""
    kind = str(action.get("kind") or "").upper()
    target = str(action.get("target") or "").strip()
    flags: set[str] = set()
    touched = ""
    if _MONEY_RE.search(target):
        flags.add("money")
    if _KEYS_RE.search(target):
        flags.add("keys")

    if kind == "READ":
        touched = _name(target)
        text = f"Read the file {touched}"
    elif kind == "CREATE":
        touched = _name(target)
        flags.add("writes")
        text = f"Create the file {touched}"
    elif kind == "EDIT":
        touched = _name(target)
        flags.add("overwrites")
        text = f"Change the file {touched}"
    elif kind == "SEARCH":
        flags.add("internet")
        text = f"Search the web for “{_plain(target, 60)}”"
    elif kind.startswith("BROWSER"):
        flags.add("internet")
        text = f"Use the web browser ({kind.split('_', 1)[-1].lower()}): {_plain(target, 60)}"
    elif kind == "SEND_EMAIL":
        flags.add("outside")
        text = "Send an email (it leaves this computer)"
    elif kind == "SEND_TELEGRAM":
        flags.add("outside")
        text = "Send a Telegram message (it leaves this computer)"
    elif kind == "FBPOST":
        flags.add("outside")
        text = "Post to Facebook (it leaves this computer)"
    elif kind == "MCP_CALL":
        parts = target.split(None, 2)
        server, tool = (parts + ["", ""])[:2]
        flags.add("internet")
        text = f"Ask the {server or 'connected'} helper to {tool.replace('_', ' ') or 'do something'}"
    elif kind in ("RUN", "RUNTERM"):
        low = target.lower()
        first = (target.split() or ["a command"])[0].split("/")[-1]
        if _DELETE_RE.search(low):
            flags.add("delete")
            touched = _last_arg(target)
            text = f"Delete {touched or 'files'}"
        elif _INSTALL_RE.search(low):
            flags.update({"install", "internet"})
            text = f"Install {_last_arg(target) or 'software'}"
        elif _RESTART_RE.search(low):
            flags.add("restart")
            text = "Restart or stop a program on this computer"
        elif _NET_RE.search(low):
            flags.add("internet")
            text = f"Contact {_host(target)}"
        elif _WRITE_RE.search(low):
            flags.add("overwrites")
            text = f"Write to a file with “{first}”"
        elif first in _READ_ONLY:
            text = f"Look something up on this computer (read only, “{first}”)"
        else:
            text = f"Run the command “{first}” on this computer"
        if _NET_RE.search(low):
            flags.add("internet")
    else:
        text = f"{kind.title() or 'Do'}: {_plain(target, 60)}".strip()

    if "keys" in flags:
        text += " (uses a login or key)"
    return _plain(text, 160), flags, touched


_RISK_WORDS = [
    ("delete", "one step deletes something"),
    ("overwrites", "one step changes or overwrites a file"),
    ("internet", "one step touches the internet"),
    ("outside", "one step sends something outside this computer"),
    ("install", "one step installs software"),
    ("restart", "one step restarts or stops a program"),
    ("keys", "one step uses a login or key"),
    ("money", "one step could spend money"),
]


def _where(flags: set[str], touched: list[str]) -> str:
    named = []
    for t in touched:
        if t and t not in named:
            named.append(t)
    lines = []
    if named:
        lines.append("Files and folders named: " + ", ".join(named[:8]) + ".")
    risks = [text for key, text in _RISK_WORDS if key in flags]
    if risks:
        lines.append("Heads up: " + "; ".join(risks) + ". I will say what it is before doing it.")
    else:
        lines.append("Everything stays in your own files unless a step says otherwise.")
    return " ".join(lines)


def _wrong(flags: set[str]) -> str:
    if "delete" in flags:
        return (
            "A step deletes something and I cannot undo that from here, so please check "
            "it is the right one before saying go ahead. If any step fails, I stop and ask."
        )
    return (
        "If a step fails, I stop and ask before doing more. Nothing is deleted or "
        "overwritten unless a step says so, and I will say what is at risk first."
    )


def build_card(reply: str, actions, request: str = "") -> dict | None:
    """The letter card for one Plan-mode turn, or None when there is no plan."""
    planned = _plan_actions(actions)
    if not planned:
        return None
    steps: list[str] = []
    touched: list[str] = []
    flags: set[str] = set()
    technical: list[str] = []
    for i, action in enumerate(planned, 1):
        text, step_flags, name = _describe(action)
        steps.append(text)
        flags |= step_flags
        touched.append(name)
        full = hide_keys(f"{action.get('kind', '')} — {action.get('target', '')}").strip()
        technical.append(f"{i}. {full}")

    count = len(steps)
    how_long = (
        f"{count} step{'s' if count != 1 else ''}, roughly a few minutes at most. "
        "This uses the current model and plan; no extra spend is assumed."
    )
    if "money" in flags:
        how_long += " One step could spend money, so I will ask first."
    lines = [GREETING, "", f"You asked me to: {_plain(request) or 'make this change'}", ""]
    lines.append("WHAT I'LL DO")
    lines.extend(f"{i}. {s}" for i, s in enumerate(steps, 1))
    lines += ["", "WHERE", _where(flags, touched), "", "WHY this way"]
    lines.append(
        "I chose the direct path that does what you asked without a larger rewrite. "
        "The alternative would add steps and risk without a clear need."
    )
    lines += ["", "HOW LONG and WHAT IT COSTS", how_long, ""]
    lines += ["WHAT COULD GO WRONG and how it can be undone", _wrong(flags), ""]
    lines += ["WHO", "Me, with any helpers named in the steps.", "", CLOSING]
    letter = hide_keys("\n".join(lines)).replace("```", "")
    return {
        "letter": letter,
        "details": "\n".join(technical),
        "steps": steps,
    }
