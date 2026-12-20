"""First-run card logic (B4): runs the real static/first_run.js in node.
Oracle: the product rule that the card shows once, only while the relative voice
is on, never over the stock setup wizard, and that what the person types is
trimmed and capped before it is sent as their first message."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "static" / "first_run.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def run(expr):
    code = f"const m=require({json.dumps(str(JS))});process.stdout.write(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20, check=True)
    return json.loads(out.stdout)


def test_shows_only_when_on_and_not_done_and_no_stock_wizard():
    assert run("m.shouldShow({enabled:true,done:false},false)") is True
    assert run("m.shouldShow({enabled:false,done:false},false)") is False
    assert run("m.shouldShow({enabled:true,done:true},false)") is False
    assert run("m.shouldShow({enabled:true,done:false},true)") is False
    assert run("m.shouldShow(null,false)") is False


def test_greeting_uses_the_name_or_stays_plain():
    assert run("m.nice('Dana')") == "Nice to meet you, Dana."
    assert run("m.nice('   ')") == "Nice to meet you."


def test_the_ask_is_trimmed_and_capped():
    assert run("m.cleanAsk('  a   bill \\n i do not get  ')") == "a bill i do not get"
    assert len(run("m.cleanAsk('x'.repeat(5000))")) == 600


def test_a_name_is_one_short_line():
    assert run("m.firstName('Da\\n  na')") == "Da na"
    assert len(run("m.firstName('y'.repeat(200))")) == 40
