"""Sensei-backed Skills and Connectors pages (api/sensei_backend.py).

Every test points the backend at a temp folder: never the real
~/.master_ai_skills or ~/.master_ai_mcp.
"""

import json
import subprocess

import pytest

from api import sensei_backend as sb


@pytest.fixture
def roots(tmp_path, monkeypatch):
    skills = tmp_path / "skills"
    mcp = tmp_path / "mcp"
    skills.mkdir()
    mcp.mkdir()
    monkeypatch.setenv("MASTER_AI_SKILLS_ROOT", str(skills))
    monkeypatch.setenv("MASTER_AI_MCP_ROOT", str(mcp))
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    return skills, mcp


def _skill(root, folder, desc="does a thing", name=None, source=None):
    d = root / folder
    d.mkdir()
    (d / "SKILL.md").write_text(
        f"---\nname: {name or folder}\ndescription: {desc}\n---\n\n# {folder}\nbody\n"
    )
    if source:
        (d / "SOURCE.md").write_text(source)
    return d


def _servers(mcp, servers):
    (mcp / "servers.json").write_text(json.dumps({"servers": servers}))


# ── skills ──────────────────────────────────────────────────────────────


def test_lists_skills_with_license_from_source_md(roots):
    skills, _ = roots
    _skill(skills, "pdf", source="From github.com/anthropics/skills\nLicense: Apache-2.0 (LICENSE.txt)\n")
    _skill(skills, "plain")
    (skills / "not-a-skill").mkdir()  # no SKILL.md: skipped
    out = sb.list_skills()
    by = {s["name"]: s for s in out["skills"]}
    assert out["backend"] == "sensei" and set(by) == {"pdf", "plain"}
    assert by["pdf"]["license"].startswith("Apache-2.0")
    assert by["plain"]["license"] is None and by["plain"]["disabled"] is False


def test_folder_name_is_the_id_even_when_frontmatter_name_differs(roots):
    skills, _ = roots
    _skill(skills, "job-hunt", name="AI Job Hunt")
    assert [s["name"] for s in sb.list_skills()["skills"]] == ["job-hunt"]


def test_toggle_writes_disabled_json_and_round_trips(roots):
    skills, _ = roots
    _skill(skills, "pdf")
    assert sb.toggle_skill("pdf", False)["ok"]
    assert json.loads((skills / "disabled.json").read_text())["disabled"] == ["pdf"]
    assert sb.list_skills()["skills"][0]["disabled"] is True
    assert sb.toggle_skill("pdf", True)["ok"]
    assert sb.list_skills()["skills"][0]["disabled"] is False
    assert (skills / "pdf" / "SKILL.md").exists()  # never moved or deleted


def test_toggle_unknown_skill_is_refused(roots):
    assert not sb.toggle_skill("nope", False)["ok"]


@pytest.mark.parametrize("bad", ["../outside", "a/../../etc", "..", "/etc", "x/y"])
def test_skill_names_cannot_leave_the_skills_folder(roots, tmp_path, bad):
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "SKILL.md").write_text("secret")
    assert sb.read_skill_content(bad) is None
    assert not sb.toggle_skill(bad, False)["ok"]


def test_reads_skill_content(roots):
    skills, _ = roots
    _skill(skills, "pdf")
    got = sb.read_skill_content("pdf")
    assert got["name"] == "pdf" and "body" in got["content"]


def test_frontmatter_parser_handles_quotes_and_missing_fence():
    assert sb.parse_simple_frontmatter('---\nname: "x"\ndescription: \'y z\'\n---\n')["description"] == "y z"
    assert sb.parse_simple_frontmatter("no fence here") == {}


# ── connectors ──────────────────────────────────────────────────────────


def test_connectors_never_show_secrets(roots):
    _, mcp = roots
    _servers(mcp, {
        "canva": {"transport": "http", "url": "https://user:pw@mcp.canva.com/mcp?token=abc",
                  "headers": {"Authorization": "Bearer SECRET"}, "enabled": True,
                  "tool_names": ["a", "b"], "oauth": True},
        "email": {"transport": "stdio", "command": "/usr/bin/python3",
                  "args": ["server.py", "--api-key", "SECRET"], "env": {"KEY": "SECRET"},
                  "enabled": False, "tool_names": []},
    })
    (mcp / "oauth").mkdir()
    (mcp / "oauth" / "canva.json").write_text("{}")
    out = sb.list_connectors()
    assert "SECRET" not in json.dumps(out) and "abc" not in json.dumps(out) and "pw@" not in json.dumps(out)
    by = {s["name"]: s for s in out["servers"]}
    assert by["canva"]["url"] == "https://mcp.canva.com/mcp"
    assert by["canva"]["signed_in"] is True and by["canva"]["tool_count"] == 2
    assert by["email"]["command"] == "python3" and by["email"]["args"] == []
    assert by["email"]["signed_in"] is False and by["email"]["status"] == "disabled"


def test_toggle_and_remove_connector(roots):
    _, mcp = roots
    _servers(mcp, {"a": {"transport": "http", "url": "https://a/mcp", "enabled": True},
                   "b": {"transport": "http", "url": "https://b/mcp", "enabled": True}})
    assert sb.toggle_connector("a", False)["ok"]
    data = json.loads((mcp / "servers.json").read_text())
    assert data["servers"]["a"]["enabled"] is False
    assert sb.remove_connector("b")["ok"]
    assert list(json.loads((mcp / "servers.json").read_text())["servers"]) == ["a"]
    assert not sb.remove_connector("zzz")["ok"]


# ── Add connector (library subprocess) ──────────────────────────────────


def _fake_library(skills, body):
    d = skills / "connector-library"
    d.mkdir()
    (d / "library_core.py").write_text(body)


def test_search_goes_through_the_library_json_mode(roots, monkeypatch):
    skills, _ = roots
    _fake_library(skills, (
        "import json,sys\n"
        "assert sys.argv[-1]=='--json'\n"
        "print(json.dumps({'ok':True,'results':[{'name':'com.canva.mcp/mcp','online':True,"
        "'query':sys.argv[2]}]}))\n"))
    monkeypatch.setenv("MASTER_AI_PYTHON", "python3")
    out = sb.registry_search("canva")
    assert out["ok"] and out["results"][0]["name"] == "com.canva.mcp/mcp"
    assert out["results"][0]["query"] == "canva"


def test_pasted_address_goes_on_stdin_not_the_command_line(roots, monkeypatch):
    skills, _ = roots
    _fake_library(skills, (
        "import json,sys\n"
        "print(json.dumps({'ok':True,'argv':sys.argv[1:],'stdin':sys.stdin.read()}))\n"))
    monkeypatch.setenv("MASTER_AI_PYTHON", "python3")
    out = sb.finish_connect("canva", "http://localhost/callback?code=ONE-TIME&state=s")
    assert "ONE-TIME" not in " ".join(out["argv"])
    assert "ONE-TIME" in out["stdin"]


def test_connect_rejects_names_that_are_not_registry_names(roots):
    for bad in ["", "canva", "--yes", "a/b; rm -rf ~"]:
        assert not sb.connect_registry(bad)["ok"]


def test_library_crash_becomes_a_plain_message(roots, monkeypatch):
    skills, _ = roots
    _fake_library(skills, "raise SystemExit('boom')\n")
    monkeypatch.setenv("MASTER_AI_PYTHON", "python3")
    out = sb.registry_search("x")
    assert out["ok"] is False and "boom" in out["message"]


def test_missing_library_is_explained(roots):
    out = sb.registry_search("x")
    assert out["ok"] is False and "isn't installed" in out["message"]


def test_backend_switch():
    import os
    old = os.environ.pop("MASTER_AI_CHAT_BACKEND", None)
    try:
        assert sb.is_sensei_backend() is False
        os.environ["MASTER_AI_CHAT_BACKEND"] = "Sensei"
        assert sb.is_sensei_backend() is True
    finally:
        os.environ.pop("MASTER_AI_CHAT_BACKEND", None)
        if old is not None:
            os.environ["MASTER_AI_CHAT_BACKEND"] = old


def test_service_home_is_not_where_sensei_lives(tmp_path, monkeypatch):
    """The WebUI service has its own HOME; MASTER_AI_USER_HOME points at the real one,
    for the page and for the library subprocess (which saves sign-in tokens)."""
    real = tmp_path / "real"
    (real / ".master_ai_skills" / "connector-library").mkdir(parents=True)
    (real / ".master_ai_skills" / "connector-library" / "library_core.py").write_text(
        "import json,os\nprint(json.dumps({'ok':True,'home':os.environ['HOME']}))\n")
    for v in ("MASTER_AI_SKILLS_ROOT", "MASTER_AI_MCP_ROOT"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "service-home"))
    monkeypatch.setenv("MASTER_AI_USER_HOME", str(real))
    monkeypatch.setenv("MASTER_AI_PYTHON", "python3")
    monkeypatch.setenv("MASTER_AI_CODE_DIR", str(tmp_path))
    assert sb._skills_root() == real / ".master_ai_skills"
    assert sb._mcp_root() == real / ".master_ai_mcp"
    assert sb.run_library(["search", "x"])["home"] == str(real)
