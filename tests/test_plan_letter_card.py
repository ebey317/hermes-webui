"""Plan letter card for the web chat (box 6, Lijah 2026-12-18 / built 2026-12-20).

In Plan mode Sensei lists the steps it WOULD take as 'planned' actions and runs
none. The web app must show those as a plain-words LETTER (not code) that Lijah
can answer with Go ahead / Edit / Stop. Oracle: the written spec
~/.master-ai-overseer/jobs/specs/plan-letter.md, items 1, 3 and 4:
required parts, a view of the real steps (every step present, nothing invented),
dangerous things spelled out in plain words, no code fences, no keys, no long paths.
Wrong behaviours caught: a card for a turn that actually ran, a card built from
Auto mode's 'about to run' actions, a delete or the internet left unmentioned,
a key or a long file path reaching the letter, the card lost on reload.
"""

import re

from api import models
from api import plan_letter as pl
from api import sensei_adapter as sa

KEY = "sk-" + "Zy9Xw8Vu" * 4


def act(kind, target, **extra):
    base = {"kind": kind, "target": target, "status": "planned", "mode_at_emission": "plan",
            "executed": False, "id": f"{kind}-{abs(hash(target)) % 10**6}"}
    base.update(extra)
    return base


PLAN = [
    act("READ", "/home/elijah/projects/master-ai-live/notes/very/deep/todo.txt"),
    act("RUN", "rm -rf /home/elijah/old-backups/2020"),
    act("RUN", f'curl -s -H "Authorization: Bearer {KEY}" https://example.com/api/data -o /tmp/data.json'),
    act("CREATE", "/home/elijah/reports/summary.md"),
]


def test_letter_has_every_required_part_in_order_and_ends_with_the_question():
    card = pl.build_card("I will tidy up.", PLAN, "clean up my old backups and fetch the data")
    text = card["letter"]
    parts = ["WHAT I'LL DO", "WHERE", "WHY this way", "HOW LONG and WHAT IT COSTS",
             "WHAT COULD GO WRONG", "WHO"]
    positions = [text.index(p) for p in parts]
    assert positions == sorted(positions)
    assert text.startswith("Dear Lijah,")
    assert "clean up my old backups" in text  # what I understood you asked for
    assert text.rstrip().endswith("Want me to go ahead, change something, or stop?")


def test_letter_is_a_view_of_the_real_steps_one_line_each_none_invented():
    card = pl.build_card("", PLAN, "do it")
    steps = card["steps"]
    assert len(steps) == len(PLAN) == 4
    for i, step in enumerate(steps, 1):
        assert f"{i}. {step}" in card["letter"]
    assert card["letter"].count("\n1. ") == 1 and "\n5. " not in card["letter"]


def test_dangerous_things_are_spelled_out_in_plain_words():
    text = pl.build_card("", PLAN, "x")["letter"].lower()
    assert "delete" in text            # rm -rf
    assert "internet" in text          # curl to a website
    assert "login" in text or "key" in text  # the Authorization header


def test_email_is_called_out_as_leaving_this_computer_and_install_and_restart_too():
    steps = [act("SEND_EMAIL", "bob@example.com"), act("RUN", "pip install requests"),
             act("RUN", "systemctl --user restart master-ai-ui.service")]
    text = pl.build_card("", steps, "x")["letter"].lower()
    assert "leaves this computer" in text or "outside this computer" in text
    assert "install" in text and "restart" in text


def test_no_code_fences_no_keys_and_no_long_paths_in_the_letter():
    card = pl.build_card("```python\nprint(1)\n```", PLAN, f"use {KEY} please")
    letter = card["letter"]
    assert "```" not in letter
    assert KEY not in letter and not re.search(r"sk-[A-Za-z0-9]{8}", letter)
    assert not re.search(r"/home/elijah/\S+/\S+", letter)  # folder or file name only
    assert "todo.txt" in letter  # the short name is kept


def test_details_keep_the_full_technical_steps_but_still_hide_keys():
    details = pl.build_card("", PLAN, "x")["details"]
    assert "/home/elijah/old-backups/2020" in details and "rm -rf" in details
    assert KEY not in details


def test_no_card_unless_it_is_a_plan_mode_plan():
    assert pl.build_card("hi", [], "x") is None
    assert pl.build_card("hi", [act("RUN", "ls", mode_at_emission="auto")], "x") is None  # Auto: about to run
    assert pl.build_card("hi", [act("RUN", "ls", status="success", executed=True)], "x") is None
    assert pl.build_card("hi", ["not a dict", None], "x") is None
    one = pl.build_card("hi", [act("RUN", "ls"), act("RUN", "pwd", mode_at_emission="auto")], "x")
    assert one and len(one["steps"]) == 1  # only the plan-mode step counts


def test_more_than_a_dozen_steps_are_all_listed_not_cut_off():
    many = [act("RUN", f"echo step{i}") for i in range(15)]
    card = pl.build_card("", many, "x")
    assert len(card["steps"]) == 15 and "15. " in card["letter"]


def test_the_card_is_saved_on_the_assistant_message_and_survives_reload(tmp_path):
    s = models.new_session(workspace=str(tmp_path))
    s.pending_user_message = "clean up"
    s.save()
    card = pl.build_card("", PLAN, "clean up")
    sa.persist_sensei_turn(s.session_id, "Here is my plan.", plan_letter=card)
    saved = models.get_session(s.session_id)
    assert saved.messages[-1]["role"] == "assistant"
    assert saved.messages[-1]["plan_letter"]["letter"] == card["letter"]


def test_plan_card_for_turn_uses_the_users_own_words_as_the_request(tmp_path):
    s = models.new_session(workspace=str(tmp_path))
    s.messages = [{"role": "user", "content": "please archive the old logs"}]
    s.save()
    card = sa.plan_card_for_turn(s.session_id, "reply", PLAN)
    assert card and "archive the old logs" in card["letter"]
    assert sa.plan_card_for_turn(s.session_id, "reply", []) is None
