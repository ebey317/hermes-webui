"""With chat routed to Sensei, the Hermes provider wizard must not appear.

Sensei already holds the provider keys; the wizard configures the unused
bundled agent. 2026-12-17: the operator set up OpenRouter in it and nothing
happened (every save was refused, and would have gone to the wrong place).
"""

from api import onboarding


def test_sensei_backend_marks_onboarding_complete(monkeypatch):
    monkeypatch.delenv("HERMES_WEBUI_SKIP_ONBOARDING", raising=False)
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    assert onboarding.get_onboarding_status()["completed"] is True


def test_default_backend_still_shows_wizard_on_fresh_install(monkeypatch):
    monkeypatch.delenv("HERMES_WEBUI_SKIP_ONBOARDING", raising=False)
    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    assert onboarding.get_onboarding_status()["completed"] is False
