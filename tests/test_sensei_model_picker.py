"""The model picker lists Sensei's models, never the bundled Hermes list,
hides embedding models and paid OpenRouter slugs, and a pick reaches Sensei."""

from api import sensei_adapter as sa

FAKE = {
    "/models": {"active": "meta::muse-spark-1.3"},
    "/models?provider=meta": {"models": [{"pin": "meta::muse-spark-1.3", "name": "muse-spark-1.3", "hint": ""}]},
    "/models?provider=nvidia": {"models": [{"pin": "nvidia::x/chat-70b", "name": "x/chat-70b"}, {"pin": "nvidia::nv-embed-v2", "name": "nv-embed-v2"}]},
    "/models?provider=openrouter": {"models": [
        {"pin": "a/free-model:free", "name": "a/free-model:free", "hint": "\U0001f193 A"},
        {"pin": "b/paid-model", "name": "b/paid-model", "hint": "\U0001f4b0"},
    ]},
}


def fake_fetch(path, timeout_s=8.0):
    if path not in FAKE:
        raise OSError("down")
    return FAKE[path]


def test_groups_come_from_sensei_and_filter_junk():
    out = sa.sensei_model_groups(fetch=fake_fetch)
    ids = {g["provider_id"]: [m["id"] for m in g["models"]] for g in out["groups"]}
    assert ids["meta"] == ["meta::muse-spark-1.3"]
    assert ids["nvidia"] == ["nvidia::x/chat-70b"]  # embedding model hidden
    assert ids["openrouter"] == ["a/free-model:free"]  # paid slug hidden
    assert "local" not in ids and "opencode" not in ids  # provider down -> skipped
    assert out["default_model"] == "meta::muse-spark-1.3"


def test_pick_is_posted_to_sensei(monkeypatch):
    monkeypatch.setattr(sa, "_sensei_get_json", fake_fetch)
    seen = []
    monkeypatch.setattr(sa.SenseiChatAdapter, "_post_json", lambda self, path, body, timeout_s=None: seen.append((path, body)) or {})
    sa.apply_sensei_model_pick("nvidia::x/chat-70b")
    sa.apply_sensei_model_pick("")
    assert seen == [("/models", {"model": "nvidia::x/chat-70b"})]


def test_get_available_models_uses_sensei_when_enabled(monkeypatch):
    from api import config

    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    monkeypatch.setattr(sa, "_sensei_get_json", fake_fetch)
    monkeypatch.setattr(sa, "sensei_model_groups", lambda fetch=fake_fetch: sa.sensei_model_groups.__wrapped__(fetch) if False else {"groups": [{"provider_id": "meta"}], "marker": 1})
    assert config.get_available_models().get("marker") == 1


def test_unknown_model_never_repins_sensei(monkeypatch):
    """The app's stale Hermes default must not override Sensei's pinned model
    (2026-12-17: openai/gpt-5.4-mini silently replaced meta::muse-spark-1.3)."""
    seen = []
    monkeypatch.setattr(sa, "_sensei_get_json", fake_fetch)
    monkeypatch.setattr(sa.SenseiChatAdapter, "_post_json", lambda self, path, body, timeout_s=None: seen.append(body) or {})
    sa.apply_sensei_model_pick("openai/gpt-5.4-mini")  # not offered by Sensei
    sa.apply_sensei_model_pick("meta::muse-spark-1.3")  # already active
    assert seen == []
    sa.apply_sensei_model_pick("nvidia::x/chat-70b")  # offered and different
    assert seen == [{"model": "nvidia::x/chat-70b"}]
