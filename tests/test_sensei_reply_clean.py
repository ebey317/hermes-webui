"""Sensei's internal wording and raw tracebacks must not reach the reader."""

from api.sensei_adapter import clean_sensei_reply


def test_done_line_is_removed_but_the_answer_stays():
    raw = "Yes, I can search for jobs. Would you like me to run a search now?\n\nDONE: offered to run an AI job search upon user confirmation."
    assert clean_sensei_reply(raw) == "Yes, I can search for jobs. Would you like me to run a search now?"


def test_ask_prefix_becomes_a_plain_question():
    raw = "ASK: What city and state should I use?\nPlease provide your location."
    assert clean_sensei_reply(raw) == "What city and state should I use?\nPlease provide your location."


def test_raw_traceback_tail_is_cut_but_the_explanation_stays():
    raw = (
        'Skill google-workspace aborted: refresh token expired/revoked, redo auth steps 3-5 in SKILL.md\n\n'
        '(raw: \n  File "/home/u/.local/lib/python3.10/site-packages/google/oauth2/_client.py", line 73, in x\n'
        "    raise exceptions.RefreshError(...)\n)"
    )
    out = clean_sensei_reply(raw)
    assert out == "Skill google-workspace aborted: refresh token expired/revoked, redo auth steps 3-5 in SKILL.md"


def test_ordinary_text_with_the_word_raw_is_untouched():
    raw = "Use (raw: meaning uncooked) carefully. Done: nothing else."
    assert clean_sensei_reply(raw) == raw


def test_non_text_and_empty_pass_through():
    assert clean_sensei_reply("") == ""
    assert clean_sensei_reply(None) is None


def test_app_note_is_prepended_once_and_names_the_browser_limit():
    from api.sensei_adapter import with_app_note

    out = with_app_note("can I edit the cards?")
    assert out.endswith("can I edit the cards?")
    assert out.count("[WEB APP:") == 1 and "BROWSER_" in out.split("]")[0]
    assert with_app_note("") == ""


def test_opened_chat_hides_the_apps_own_notes_from_the_persons_words(tmp_path):
    from api.sensei_chat import _parse_chat
    from api.sensei_adapter import with_app_note, with_mode_prefix

    sent = with_app_note(with_mode_prefix("can I edit the cards?", mode="plan"))
    chat = tmp_path / "1790000002.chat"
    chat.write_text(
        "[2026-12-18 02:00:00 PM] You: [API REQUEST] source: pupil\n"
        "rules...\n[USER PROMPT] " + sent + "\n[Current task list — 1/1 done] x\n"
        "[2026-12-18 02:00:02 PM] AI: yes\n",
        encoding="utf-8",
    )
    assert _parse_chat(chat)[0]["content"] == "can I edit the cards?"


def test_raw_command_lines_are_hidden_but_the_prose_and_output_stay():
    raw = (
        'SEARCH: "placard" site:app\n'
        "Looking for where the cards are defined.\n"
        'RUN: grep -r "card" ~/app | head -30\n'
        "Searching the source files.\n\n"
        "— server-dispatched output —\n"
        '$ grep -r "card" ~/app | head -30\n'
        "static/index.html:481: <button class=\"suggestion\">"
    )
    out = clean_sensei_reply(raw)
    assert "SEARCH:" not in out and "RUN:" not in out
    assert "Looking for where the cards are defined." in out
    assert "static/index.html:481" in out


def test_browser_directives_are_hidden_whatever_their_suffix():
    assert clean_sensei_reply("BROWSER_NAV: http://x\nOpening the page.") == "Opening the page."
    assert clean_sensei_reply("BROWSER_WAIT: 2000") == ""


def test_normal_sentences_that_mention_run_or_search_are_kept():
    text = "You can run the tests with pytest.\nSearch: is a word I like.\nRUN is a command."
    assert clean_sensei_reply(text) == text
