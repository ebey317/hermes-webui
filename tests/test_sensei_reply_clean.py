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
