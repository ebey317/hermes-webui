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
