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


def test_sensei_reply_is_saved_into_the_chat(tmp_path, monkeypatch):
    """The reply must be stored and the running state cleared; otherwise the
    app shows 'Response interrupted' after every Sensei answer."""
    from api import models

    s = models.new_session(workspace=str(tmp_path))
    s.pending_user_message = "hello there"
    s.active_stream_id = "stream-1"
    s.pending_started_at = 1700000000
    s.save()
    sa.persist_sensei_turn(s.session_id, "Hi back!")
    saved = models.get_session(s.session_id)
    roles = [(m["role"], m["content"]) for m in saved.messages]
    assert roles == [("user", "hello there"), ("assistant", "Hi back!")]
    assert saved.active_stream_id is None and saved.pending_user_message is None


def test_done_event_carries_the_finished_chat(tmp_path):
    """The page swaps its chat for done.session. An id-only payload emptied the
    chat and showed the welcome screen after every reply."""
    from api import models

    s = models.new_session(workspace=str(tmp_path))
    s.pending_user_message = "hello"
    s.active_stream_id = "st"
    s.pending_started_at = 1700000000
    s.save()
    events = []
    adapter = sa.SenseiChatAdapter()
    adapter._replies = ["Hi back!"]
    translator = sa.SenseiEventTranslator(lambda e, d: None)
    adapter._finish(s.session_id, "st", translator, {"done": True}, lambda e, d: events.append((e, d)), None)
    done = dict(events)["done"]
    msgs = [(m["role"], m["content"]) for m in done["session"]["messages"]]
    assert msgs == [("user", "hello"), ("assistant", "Hi back!")]
    assert [e for e, _ in events] == ["done", "stream_end"]


def test_skills_panel_lists_senseis_skills_not_hermes():
    def fetch(path, timeout_s=8.0):
        assert path == "/skills"
        return {"skills": [{"name": "zeta", "description": "z"}, {"name": "common-use-ai", "description": "Common AI", "version": "1"}, {"description": "nameless"}]}

    out = sa.sensei_skills_payload(fetch=fetch)
    assert [s["name"] for s in out["skills"]] == ["common-use-ai", "zeta"]
    assert all(s["enabled"] is True for s in out["skills"])


def test_skills_panel_survives_sensei_being_down():
    def fetch(path, timeout_s=8.0):
        raise OSError("down")

    assert sa.sensei_skills_payload(fetch=fetch) == {"skills": []}


def test_usage_payload_prefers_real_tokens_and_window():
    from api.sensei_adapter import sensei_usage_payload

    status = {"ctx_window": 200000, "ctx_tokens": 50000}
    out = sensei_usage_payload({"messages": [{"content": "x" * 4000}]}, fetch=lambda p: status)
    assert out == {"context_length": 200000, "last_prompt_tokens": 50000}


def test_usage_payload_estimates_chars_over_four_when_no_real_count():
    from api.sensei_adapter import sensei_usage_payload

    msgs = [{"content": "a" * 4000}, {"content": "b" * 4000}]
    out = sensei_usage_payload({"messages": msgs}, fetch=lambda p: {"ctx_window": 1000000, "ctx_tokens": None})
    assert out == {"context_length": 1000000, "last_prompt_tokens": 2000}


def test_usage_payload_is_empty_when_window_unknown_or_sensei_down():
    from api.sensei_adapter import sensei_usage_payload

    assert sensei_usage_payload({}, fetch=lambda p: {"ctx_window": None}) == {}

    def boom(path):
        raise OSError("down")

    assert sensei_usage_payload({}, fetch=boom) == {}


def test_persisted_reply_keeps_the_model_that_really_answered(monkeypatch):
    saved = {}

    class _S:
        messages: list = []
        pending_user_message = None
        pending_attachments: list = []
        pending_started_at = None
        pending_user_source = None
        active_stream_id = "x"

        def save(self):
            saved["messages"] = list(self.messages)

    import api.models as models
    import api.streaming as streaming
    from api.sensei_adapter import persist_sensei_turn

    monkeypatch.setattr(models, "get_session", lambda sid: _S())
    monkeypatch.setattr(streaming, "_materialize_pending_user_turn_before_error", lambda s: None)
    assert persist_sensei_turn("sid", "hello", model="nvidia/nemotron-3-ultra-550b-a55b")
    assert saved["messages"][-1]["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    saved.clear()
    _S.messages = []
    assert persist_sensei_turn("sid", "hello")
    assert "model" not in saved["messages"][-1]


def test_venice_models_from_sensei_get_their_own_group():
    """Overseer box 2 (2026-12-20): Sensei serves 145 Venice models but the picker's
    fixed provider list had no Venice entry, so none showed. Oracle: Sensei's
    /models?provider=venice answer, pins as Sensei returns them."""
    data = dict(FAKE)
    data["/models?provider=venice"] = {"models": [
        {"pin": "venice::gemini-4-carbon", "name": "gemini-4-carbon"},
        {"pin": "venice::text-embedding-bge-m3", "name": "text-embedding-bge-m3"},
    ]}
    out = sa.sensei_model_groups(fetch=lambda p, timeout_s=8.0: data[p] if p in data else (_ for _ in ()).throw(OSError("down")))
    groups = {g["provider_id"]: g for g in out["groups"]}
    assert [m["id"] for m in groups["venice"]["models"]] == ["venice::gemini-4-carbon"]  # embedding hidden
    assert groups["venice"]["provider"] == "Venice"
