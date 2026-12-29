"""Sensei-backed Skills and Connectors pages.

When ``MASTER_AI_CHAT_BACKEND=sensei``, the WebUI exposes Sensei's own skills
(``~/.master_ai_skills/<name>/SKILL.md``) and connectors
(``~/.master_ai_mcp/servers.json``) instead of Hermes's profile state. This
module is the source of truth for that view and is intentionally stdlib-only
(no ``agent`` / ``tools.skills_tool`` imports) so the WebUI never breaks when
the Hermes Agent package is missing.

The contract with the front-end matches the existing Hermes endpoints, so the
panels keep working unchanged. The Connectors page additionally gains an
"Add connector" flow that talks to the official MCP Registry and to
``~/.master_ai_skills/connector-library/library_core.py`` (a subprocess, so
we never load Sensei-only modules like ``mcp_oauth`` into the WebUI process).

Override roots via env vars for tests:
    MASTER_AI_SKILLS_ROOT   default ~/.master_ai_skills
    MASTER_AI_MCP_ROOT      default ~/.master_ai_mcp
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Maximum bytes of a SKILL.md we read for frontmatter parsing (description,
# name, license). Keep it small: the body's full content comes back through
# /api/skills/content.
_FRONTMATTER_HEAD_BYTES = 4000

# Truncate UI-visible SOURCE.md / LICENSE.txt text so a giant README-style
# source file doesn't blow up the Skills panel response.
_SOURCE_TEXT_LIMIT = 2000

# How long we wait for ``library_core.py`` to talk to the MCP Registry and
# back. The registry calls are the slow part; everything else is local.
_LIBRARY_TIMEOUT_S = 60

# How long we wait for the registry HTTP GET (the WebUI itself fetching).
_REGISTRY_TIMEOUT_S = 15

# Where the MCP Registry lives. Same URL the connector-library skill uses.
_REGISTRY_BASE = "https://registry.modelcontextprotocol.io/v0/servers"


def _skills_root() -> Path:
    override = os.environ.get("MASTER_AI_SKILLS_ROOT", "").strip()
    if override:
        return Path(override).expanduser()
    return Path(os.path.expanduser("~/.master_ai_skills"))


def _mcp_root() -> Path:
    override = os.environ.get("MASTER_AI_MCP_ROOT", "").strip()
    if override:
        return Path(override).expanduser()
    return Path(os.path.expanduser("~/.master_ai_mcp"))


def is_sensei_backend() -> bool:
    """True when the WebUI should serve Sensei skills/connectors."""
    return os.environ.get("MASTER_AI_CHAT_BACKEND", "").strip().lower() == "sensei"


# ───────────────────────────────────────────────────────────── frontmatter ──


def parse_simple_frontmatter(content: str) -> dict[str, str]:
    """Parse a YAML frontmatter block with stdlib only.

    Supports the shapes Sensei's skills actually use:
        key: value
        key: "double quoted"
        key: 'single quoted'
        key: >
            folded block scalar (lines joined with single spaces)
        key: |
            literal block scalar (newlines preserved)

    No nested mappings, no lists, no anchors. Returns ``{}`` when the file has
    no frontmatter or the closing fence is missing. Never raises — a skill
    with malformed frontmatter shows up with a short name and empty
    description, which is preferable to a 500 on /api/skills.
    """
    if not content:
        return {}
    # Tolerate a leading BOM and stray whitespace before the opening fence.
    head = content.lstrip("\ufeff").lstrip(" \t\r\n")
    if not head.startswith("---"):
        return {}
    # Drop whatever we trimmed off the front so our line indices line up.
    consumed_prefix = len(content) - len(head)
    body = head
    if consumed_prefix and not body.startswith("---"):
        # We trimmed non-newline junk; refuse to parse rather than guess.
        return {}
    lines = body.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}

    out: dict[str, str] = {}
    i = 1
    while i < end:
        raw = lines[i]
        if not raw.strip() or raw.lstrip().startswith("#"):
            i += 1
            continue
        # A line at column 0 starts a new key; continuation lines must be indented.
        leading = len(raw) - len(raw.lstrip(" "))
        if leading != 0:
            i += 1
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", raw)
        if not m:
            i += 1
            continue
        key = m.group(1)
        rest = m.group(2).rstrip()

        # Block scalar indicator: > folded or | literal
        if rest in (">", "|", ">-", "|-", ">+", "|+"):
            style = rest[0]
            i += 1
            collected: list[str] = []
            block_indent: int | None = None
            while i < end:
                nxt = lines[i]
                if not nxt.strip():
                    collected.append("")
                    i += 1
                    continue
                indent = len(nxt) - len(nxt.lstrip(" "))
                if indent == 0:
                    break
                if block_indent is None:
                    block_indent = indent
                # Strip the first-line indent only; keep any deeper indentation.
                collected.append(nxt[block_indent:].rstrip() if indent == block_indent else nxt.lstrip())
                i += 1
            # Trim trailing blank lines.
            while collected and collected[-1] == "":
                collected.pop()
            if style == ">":
                value = " ".join(p for p in collected if p).strip()
            else:
                value = "\n".join(collected).strip()
            out[key] = value
            continue

        # Quoted string — keep the interior verbatim.
        if len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in ('"', "'"):
            out[key] = rest[1:-1]
            i += 1
            continue
        # Plain scalar — strip trailing inline ``# comment`` only when the hash
        # is preceded by whitespace, to avoid mangling ``license: Apache-2.0``.
        out[key] = re.sub(r"\s+#.*$", "", rest).strip()
        i += 1
    return out


def _skill_exists(root: Path, name: str) -> bool:
    """True when a folder named *name* exists and contains a SKILL.md.

    Also accepts matches against the frontmatter ``name:`` so a folder named
    ``ai-job-search`` with ``name: ai-job-search`` resolves the same way as a
    folder named ``AI-Job-Search`` with ``name: ai-job-search``.
    """
    if not root.exists():
        return False
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-/]*", name or ""):
        return False
    direct = root / name
    if direct.is_dir() and (direct / "SKILL.md").exists():
        return True
    for entry in root.iterdir():
        if not entry.is_dir():
            continue
        md = entry / "SKILL.md"
        if not md.exists():
            continue
        try:
            head = md.read_text("utf-8", errors="replace")[:_FRONTMATTER_HEAD_BYTES]
        except OSError:
            continue
        if parse_simple_frontmatter(head).get("name") == name:
            return True
    return False


def _read_disabled_file(root: Path) -> set[str]:
    """Read ``<root>/disabled.json``; return the disabled-name set.

    The file is a small JSON sidecar maintained by /api/skills/toggle so we
    never have to delete or rename skill folders to flip the bit.
    """
    p = root / "disabled.json"
    if not p.exists():
        return set()
    try:
        data = json.loads(p.read_text("utf-8"))
    except (json.JSONDecodeError, OSError):
        return set()
    if not isinstance(data, dict):
        return set()
    raw = data.get("disabled", [])
    if not isinstance(raw, list):
        return set()
    return {str(n).strip() for n in raw if str(n).strip()}


def _write_disabled_file(root: Path, names: set[str]) -> None:
    """Write ``<root>/disabled.json`` atomically."""
    p = root / "disabled.json"
    payload = {"version": 1, "disabled": sorted(names)}
    tmp = p.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2) + "\n", "utf-8")
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


_LICENSE_NAME_RE = re.compile(r"license\s*[:\-]\s*([A-Za-z0-9\-\.\+ ]{2,60})", re.IGNORECASE)


def _read_source_and_license(skill_dir: Path) -> tuple[str | None, str | None]:
    """Return truncated SOURCE.md text and a short license name, if present.

    LICENSE.txt files are the full Apache/MIT text — too noisy for a list view.
    SOURCE.md usually carries a ``License: <spdx-id>`` line; we lift the first
    match so the WebUI shows ``Apache-2.0`` instead of 200 lines of legalese.
    """
    source = None
    license_name = None
    sp = skill_dir / "SOURCE.md"
    if sp.is_file():
        try:
            source = sp.read_text("utf-8", errors="replace").strip()
        except OSError:
            source = None
        if source:
            m = _LICENSE_NAME_RE.search(source)
            if m:
                license_name = m.group(1).strip().rstrip(",.;")
            if len(source) > _SOURCE_TEXT_LIMIT:
                source = source[: _SOURCE_TEXT_LIMIT - 1] + "…"
    if license_name is None and (skill_dir / "LICENSE.txt").is_file():
        license_name = "LICENSE.txt present (no SPDX id in SOURCE.md)"
    return source, license_name


def _description_from_body(body: str) -> str:
    """Fall back to the first non-blank, non-heading line of the body."""
    for line in body.strip().split("\n"):
        s = line.strip()
        if s and not s.startswith("#"):
            return s
    return ""


def list_skills() -> dict[str, Any]:
    """Return Sensei's skill inventory in the same shape the front-end expects.

    Each entry has: name, description, category (always None for Sensei),
    disabled, source (SOURCE.md text), license (LICENSE.txt text), path.
    """
    root = _skills_root()
    if not root.exists():
        return {
            "skills": [],
            "categories": [],
            "count": 0,
            "backend": "sensei",
            "message": f"No Sensei skills directory at {root}",
        }
    disabled = _read_disabled_file(root)
    skills: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        skill_md = entry / "SKILL.md"
        if not skill_md.exists():
            continue
        try:
            content = skill_md.read_text("utf-8", errors="replace")
        except OSError:
            continue
        head = content[:_FRONTMATTER_HEAD_BYTES]
        meta = parse_simple_frontmatter(head)
        name = str(meta.get("name") or entry.name)[:64]
        description = str(meta.get("description") or "").strip()
        if not description:
            # Strip the frontmatter and take the first body line.
            parts = content.split("---", 2)
            body = parts[2] if len(parts) >= 3 else ""
            description = _description_from_body(body)
        if len(description) > 240:
            description = description[: 240 - 3] + "…"
        source_text, license_text = _read_source_and_license(entry)
        skills.append({
            "name": name,
            "description": description,
            "category": None,
            "disabled": name in disabled,
            "source": source_text,
            "license": license_text,
            "path": str(skill_md),
        })
    return {
        "skills": skills,
        "categories": [],
        "count": len(skills),
        "backend": "sensei",
    }


def read_skill_content(name: str) -> dict[str, Any] | None:
    """Return the full SKILL.md for one skill, or None if not found."""
    root = _skills_root()
    if not root.exists():
        return None
    # Prefer exact folder match; fall back to frontmatter-name match.
    skill_dir = root / name
    if not (skill_dir.is_dir() and (skill_dir / "SKILL.md").exists()):
        skill_dir = None
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            md = entry / "SKILL.md"
            if not md.exists():
                continue
            try:
                head = md.read_text("utf-8", errors="replace")[:_FRONTMATTER_HEAD_BYTES]
            except OSError:
                continue
            if parse_simple_frontmatter(head).get("name") == name:
                skill_dir = entry
                break
    if skill_dir is None:
        return None
    skill_md = skill_dir / "SKILL.md"
    try:
        content = skill_md.read_text("utf-8")
    except OSError:
        return None
    return {
        "name": name,
        "content": content,
        "path": str(skill_md),
        "linked_files": {},
    }


def toggle_skill(name: str, enabled: bool) -> dict[str, Any]:
    """Toggle a Sensei skill's enabled state via the disabled.json sidecar."""
    root = _skills_root()
    if not root.exists():
        return {"ok": False, "error": f"Skills directory not found: {root}"}
    if not _skill_exists(root, name):
        return {"ok": False, "error": f"Skill '{name}' not found"}
    disabled = _read_disabled_file(root)
    if enabled:
        disabled.discard(name)
    else:
        disabled.add(name)
    try:
        _write_disabled_file(root, disabled)
    except OSError as e:
        return {"ok": False, "error": f"could not write disabled.json: {e}"}
    return {"ok": True, "name": name, "enabled": bool(enabled)}


# ────────────────────────────────────────────────────────── connectors ──


def _read_servers_file(root: Path) -> tuple[dict[str, Any] | None, str | None]:
    sp = root / "servers.json"
    if not sp.exists():
        return None, f"servers.json not found at {sp}"
    try:
        data = json.loads(sp.read_text("utf-8"))
    except json.JSONDecodeError as e:
        return None, f"could not parse servers.json: {e}"
    except OSError as e:
        return None, f"could not read servers.json: {e}"
    if not isinstance(data, dict):
        return None, "servers.json root is not an object"
    return data, None


def _server_status(cfg: dict[str, Any], enabled: bool, valid: Any) -> str:
    """Mirror the Hermes status vocabulary so the front-end badges line up."""
    if valid is False or "valid" in cfg and cfg.get("valid") is False and cfg.get("problems"):
        return "invalid_config"
    if not enabled:
        return "disabled"
    if cfg.get("transport") not in ("stdio", "http", "sse"):
        return "invalid_config"
    return "configured"


def list_connectors() -> dict[str, Any]:
    """Return Sensei's connector inventory from ~/.master_ai_mcp/servers.json.

    Each entry has: name, transport, url, command, args, enabled, tool_count,
    tool_names, signed_in (oauth/<name>.json exists), valid, problems,
    server_info, status, added, last_validated. ``env`` and ``headers`` are
    deliberately NOT exposed — the WebUI never displays secret material.
    """
    root = _mcp_root()
    data, err = _read_servers_file(root)
    if data is None:
        return {
            "servers": [],
            "toggle_supported": True,
            "reload_required": False,
            "backend": "sensei",
            "error": err,
        }
    servers = data.get("servers", {})
    if not isinstance(servers, dict):
        servers = {}
    oauth_dir = root / "oauth"
    out: list[dict[str, Any]] = []
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        transport = str(cfg.get("transport", "stdio") or "stdio")
        enabled = bool(cfg.get("enabled", True))
        valid = cfg.get("valid")
        problems = cfg.get("problems", [])
        if not isinstance(problems, list):
            problems = []
        tool_names = cfg.get("tool_names", [])
        if not isinstance(tool_names, list):
            tool_names = []
        server_info = cfg.get("server_info", {})
        if not isinstance(server_info, dict):
            server_info = {}
        oauth_path = oauth_dir / f"{name}.json"
        signed_in = oauth_path.is_file()
        entry: dict[str, Any] = {
            "name": name,
            "transport": transport,
            "url": cfg.get("url"),
            "command": cfg.get("command"),
            "args": cfg.get("args", []) if isinstance(cfg.get("args"), list) else [],
            "enabled": enabled,
            "tool_count": len(tool_names),
            "tool_names": [str(t) for t in tool_names],
            "signed_in": signed_in,
            "valid": valid,
            "problems": problems,
            "server_info": server_info,
            "added": cfg.get("added"),
            "last_validated": cfg.get("last_validated"),
            "status": _server_status(cfg, enabled, valid),
        }
        out.append(entry)
    out.sort(key=lambda e: e["name"].lower())
    return {
        "servers": out,
        "toggle_supported": True,
        "reload_required": False,
        "backend": "sensei",
    }


def toggle_connector(name: str, enabled: bool) -> dict[str, Any]:
    """Flip the ``enabled`` bit on one connector and persist servers.json."""
    root = _mcp_root()
    data, err = _read_servers_file(root)
    if data is None:
        return {"ok": False, "error": err}
    servers = data.get("servers", {})
    if not isinstance(servers, dict) or name not in servers or not isinstance(servers[name], dict):
        return {"ok": False, "error": f"MCP server '{name}' not found"}
    servers[name]["enabled"] = bool(enabled)
    data["servers"] = servers
    sp = root / "servers.json"
    tmp = sp.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", "utf-8")
        os.replace(tmp, sp)
    except OSError as e:
        return {"ok": False, "error": f"could not write servers.json: {e}"}
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return {"ok": True, "name": name, "enabled": bool(enabled)}


def remove_connector(name: str) -> dict[str, Any]:
    """Delete a connector entry from servers.json. OAuth tokens are left in
    place so a re-connect picks up the existing sign-in if still valid."""
    root = _mcp_root()
    data, err = _read_servers_file(root)
    if data is None:
        return {"ok": False, "error": err}
    servers = data.get("servers", {})
    if not isinstance(servers, dict) or name not in servers:
        return {"ok": False, "error": f"MCP server '{name}' not found"}
    del servers[name]
    data["servers"] = servers
    sp = root / "servers.json"
    tmp = sp.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", "utf-8")
        os.replace(tmp, sp)
    except OSError as e:
        return {"ok": False, "error": f"could not write servers.json: {e}"}
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return {"ok": True, "deleted": name}


# ────────────────────────────────────────── library subprocess (connector add) ──


def _library_path() -> Path:
    return _skills_root() / "connector-library" / "library_core.py"


def run_library(argv: list[str], timeout: int = _LIBRARY_TIMEOUT_S) -> dict[str, Any]:
    """Run connector-library/library_core.py with *argv* and capture stdout.

    The library is a subprocess, not an import, so its private deps
    (``mcp_oauth``, ``sensei_mcp_client``) never load inside the WebUI process.
    Output is the same plain text the library prints to a terminal — the
    WebUI just renders it verbatim into the "Add connector" dialog.
    """
    lib = _library_path()
    if not lib.is_file():
        return {"ok": False, "error": f"library not found: {lib}"}
    try:
        completed = subprocess.run(
            [sys.executable, str(lib), *argv],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"library timed out after {timeout}s"}
    except OSError as e:
        return {"ok": False, "error": f"could not run library: {e}"}
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout or "",
        "stderr": completed.stderr or "",
    }


def connect_registry(name: str) -> dict[str, Any]:
    """Step 1 of the "Add connector" flow: invoke ``library_core.py connect``."""
    return run_library(["connect", name, "--yes"])


def finish_connect(local: str, pasted: str) -> dict[str, Any]:
    """Step 2: ``library_core.py finish`` with the address pasted back by the user."""
    return run_library(["finish", local, pasted])


# ────────────────────────────────────────────── MCP Registry search proxy ──


def _registry_search_via_library(query: str, limit: int = 8) -> dict[str, Any] | None:
    """Try ``library_core.py`` first; it ranks results so the company's own
    connector beats lookalikes. Returns None on failure so the caller can fall
    back to a direct registry GET."""
    lib = _library_path()
    if not lib.is_file():
        return None
    try:
        completed = subprocess.run(
            [sys.executable, str(lib), "search", query],
            capture_output=True,
            text=True,
            timeout=_LIBRARY_TIMEOUT_S,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if completed.returncode != 0 or not completed.stdout:
        return None
    return {
        "ok": True,
        "via": "library",
        "output": completed.stdout,
        "stderr": completed.stderr or "",
    }


def _registry_search_direct(query: str, limit: int = 8) -> dict[str, Any]:
    """Direct GET against the registry. Used when library_core.py is missing
    or its subprocess failed — we still want the page to show real results."""
    url = f"{_REGISTRY_BASE}?{urllib.parse.urlencode({'search': query, 'limit': max(limit * 6, 50)})}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                   "User-Agent": "master-ai-webui"})
        with urllib.request.urlopen(req, timeout=_REGISTRY_TIMEOUT_S) as r:
            raw = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError) as e:
        return {"ok": False, "error": f"registry unreachable: {e}", "results": []}
    servers = raw.get("servers", []) if isinstance(raw, dict) else []
    if not isinstance(servers, list):
        servers = []
    # Keep one card per name, prefer the one marked isLatest.
    latest: dict[str, dict[str, Any]] = {}
    for s in servers:
        if not isinstance(s, dict):
            continue
        v = s.get("server", s)
        if not isinstance(v, dict):
            continue
        meta = (s.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
        if not isinstance(meta, dict):
            meta = {}
        if meta.get("status") in ("deleted", "deprecated"):
            continue
        name = v.get("name")
        if not name:
            continue
        if name not in latest or meta.get("isLatest"):
            latest[name] = v
    cards: list[dict[str, Any]] = []
    for name, v in latest.values():
        remotes = v.get("remotes") or []
        if not isinstance(remotes, list):
            remotes = []
        remote = None
        for r in remotes:
            if isinstance(r, dict) and r.get("url", "").startswith("https://") and r.get("type") in ("streamable-http", "sse"):
                remote = r
                break
        cards.append({
            "name": name,
            "description": (v.get("description") or "").strip()[:240],
            "title": v.get("title"),
            "version": v.get("version"),
            "remote_url": remote.get("url") if isinstance(remote, dict) else None,
            "remote_type": remote.get("type") if isinstance(remote, dict) else None,
            "online": remote is not None,
        })
    cards.sort(key=lambda c: c["name"])
    return {"ok": True, "via": "registry", "results": cards[:limit], "count": len(cards[:limit])}


def registry_search(query: str, limit: int = 8) -> dict[str, Any]:
    """Search the MCP Registry for *query*; prefer the library's ranked cards.

    Falls back to a direct registry GET when the library is missing or its
    subprocess failed. The library prints multi-line plain-text cards; the
    direct call returns structured JSON we keep so the WebUI can render
    either shape.
    """
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "query is required", "results": []}
    via_library = _registry_search_via_library(q, limit=limit)
    if via_library is not None and via_library.get("output"):
        return via_library
    return _registry_search_direct(q, limit=limit)
