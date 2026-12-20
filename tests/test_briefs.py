"""Daily briefs: read today's files, keep the order, never pass unsafe links."""

import json
from datetime import date

from api import briefs

DAY = date(2026, 12, 18)


def _write(tmp_path, kind, body, day="2026-12-18"):
    (tmp_path / f"{day}-{kind}.json").write_text(json.dumps(body), encoding="utf-8")


def test_returns_only_todays_briefs_in_day_order(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write(tmp_path, "evening", {"headline": "Wrap-up", "items": []})
    _write(tmp_path, "morning", {"headline": "Good morning", "items": [{"text": "Call Dana", "link": "https://example.com/x"}]})
    _write(tmp_path, "midday", {"headline": "Old news"}, day="2026-12-17")
    out = briefs.load_today(DAY)
    assert out["date"] == "2026-12-18"
    assert [b["kind"] for b in out["briefs"]] == ["morning", "evening"]
    assert out["briefs"][0]["items"][0] == {"text": "Call Dana", "link": "https://example.com/x"}


def test_unsafe_links_are_dropped_but_text_stays(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write(tmp_path, "morning", {"headline": "h", "items": [
        {"text": "a", "link": "javascript:alert(1)"},
        {"text": "b", "link": "//evil.example/x"},
        {"text": "c", "link": "/?panel=common-ai"},
    ]})
    items = briefs.load_today(DAY)["briefs"][0]["items"]
    assert [i["link"] for i in items] == ["", "", "/?panel=common-ai"]
    assert [i["text"] for i in items] == ["a", "b", "c"]


def test_missing_or_broken_files_give_an_empty_day(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path / "nope"))
    assert briefs.load_today(DAY)["briefs"] == []
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    (tmp_path / "2026-12-18-morning.json").write_text("{not json", encoding="utf-8")
    assert briefs.load_today(DAY)["briefs"] == []


# ── Markdown briefs: the format ~/wt/briefs brief_writer.py actually writes ──

MORNING_MD = """\
# Morning brief — 2026-12-18

3 open items in the project right now.

## Still open

- 7. Ctrl+K command palette, context meter — [source](file:///home/u/MD/PROGRESS.md#L61)
- 9. Localhost serving for the wrapper (needs Lijah's yes) — [source](file:///home/u/MD/PROGRESS.md#L63)
- 10. Tahuti panel in the fork — [source](file:///home/u/MD/PROGRESS.md#L64)

## Recent notes

- 2026-12-18 hy4 - voice events READY — [source](file:///home/u/MD/HANDOFF.md#L2513)

## Landed on git today

- Fix the squeaky door for real (cccc333) — [code](file:///home/u/projects/repo)
"""

EVENING_MD = """\
# End-of-day roundup — 2026-12-18

## Done today

- done today: watered the plants 2026-12-18 — [source](file:///home/u/MD/PROGRESS.md#L12)

## Carries over

- 6. add the tea timer — [source](file:///home/u/MD/PROGRESS.md#L14)
"""


def _write_md(tmp_path, kind, body, day="2026-12-18"):
    (tmp_path / f"{day}-{kind}.md").write_text(body, encoding="utf-8")


def test_markdown_briefs_are_parsed_into_headline_items_and_sources(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write_md(tmp_path, "morning", MORNING_MD)
    out = briefs.load_today(DAY)
    assert [b["kind"] for b in out["briefs"]] == ["morning"]
    brief = out["briefs"][0]
    # Headline is the plain-words count line under the title.
    assert brief["headline"] == "3 open items in the project right now."
    texts = [i["text"] for i in brief["items"]]
    assert "7. Ctrl+K command palette, context meter" in texts
    # Markdown link syntax never reaches the page text.
    assert not any("[source]" in t for t in texts)
    assert not any("](" in t for t in texts)
    first = brief["items"][0]
    assert first["link"] == "file:///home/u/MD/PROGRESS.md#L61"
    # Source shown as plain text, derived only from the link.
    assert first["source"] == "PROGRESS.md #L61"
    code_item = brief["items"][-1]
    assert code_item["source"] == "repo"


def test_markdown_fills_gaps_but_json_wins_per_kind(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write_md(tmp_path, "morning", MORNING_MD)
    _write_md(tmp_path, "evening", EVENING_MD)
    _write(tmp_path, "morning", {"headline": "JSON morning", "items": []})
    out = briefs.load_today(DAY)
    assert [b["kind"] for b in out["briefs"]] == ["morning", "evening"]
    assert out["briefs"][0]["headline"] == "JSON morning"
    assert out["briefs"][1]["headline"] == "End-of-day roundup — 2026-12-18"


def test_unsafe_markdown_links_are_dropped_but_text_stays(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write_md(tmp_path, "morning", "# Morning brief\n\n- bad one — [x](javascript:alert(1))\n- good one — [y](file:///home/u/MD/PROGRESS.md#L2)\n")
    items = briefs.load_today(DAY)["briefs"][0]["items"]
    assert items[0]["text"] == "bad one"
    assert items[0]["link"] == ""
    assert items[1]["link"] == "file:///home/u/MD/PROGRESS.md#L2"


def test_symlink_escape_is_refused_nothing_outside_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path / "briefs"))
    outside = tmp_path / "secret.md"
    outside.write_text("TOP SECRET", encoding="utf-8")
    inside = tmp_path / "briefs"
    inside.mkdir()
    (inside / f"{DAY.isoformat()}-morning.md").symlink_to(outside)
    out = briefs.load_today(DAY)
    assert out["briefs"] == []
    assert all("TOP SECRET" not in str(i) for b in out["briefs"] for i in b["items"])
    assert "TOP SECRET" not in str(out)


def test_malformed_day_reads_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    _write_md(tmp_path, "morning", MORNING_MD)
    for bad_day in ("../../etc/passwd", "2026-12-18/../../x", "2026-12-18;rm", ""):
        out = briefs.load_today(bad_day)
        assert out["briefs"] == []


def test_only_whitelisted_names_are_ever_read(tmp_path, monkeypatch):
    monkeypatch.setenv(briefs.ENV_DIR, str(tmp_path))
    canary = "CANARY-NOT-A-BRIEF"
    (tmp_path / f"{DAY.isoformat()}-other.md").write_text(canary, encoding="utf-8")
    (tmp_path / f"{DAY.isoformat()}-morning.md.bak").write_text(canary, encoding="utf-8")
    _write_md(tmp_path, "evening", EVENING_MD)
    out = briefs.load_today(DAY)
    assert [b["kind"] for b in out["briefs"]] == ["evening"]
    assert canary not in str(out)
