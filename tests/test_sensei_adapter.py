"""Sensei adapter tests: fake Sensei server + the REAL fork server.

A fake Sensei (stdlib http.server on a random 127.0.0.1 port) replays real
/agui/run SSE scripts and /chat/continue JSON. A private fork-server
subprocess runs with MASTER_AI_CHAT_BACKEND=sensei, so every turn goes
through api/sensei_adapter.py and the REAL routes:

- POST /api/session/new, POST /api/chat/start (real seam entry)
- GET /api/chat/stream (real SSE drain of STREAMS[stream_id])
- GET /api/approval/pending, POST /api/approval/respond (real approval path)
- the adapter POSTs to the fake Sensei and translates, never executing

Unit tests at the end cover the pure SSE parser and the event translator
directly (no server needed).
"""

import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
STUB_AGENT_DIR = "/tmp/opencode/hom-empty-agent"

pytestmark = pytest.mark.timeout(180)


# ── HTTP helpers ──────────────────────────────────────────────────────────
def http_post(base, path, body, timeout=60):
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}"), r.status
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode() or "{}"), e.code
        except Exception:
            return {}, e.code


def http_get(base, path, timeout=30):
    with urllib.request.urlopen(base + path, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}"), r.status


def read_sse_events(base, stream_id, deadline_s=90):
    """GET /api/chat/stream until stream_end or the deadline. Real SSE drain."""
    events = []
    url = base + f"/api/chat/stream?stream_id={stream_id}"
    req = urllib.request.Request(url, headers={"Accept": "text/event-stream"})
    deadline = time.time() + deadline_s
    buf = b""
    cur_event = None
    cur_data: list[str] = []
    with urllib.request.urlopen(req, timeout=deadline_s) as resp:
        while time.time() < deadline:
            chunk = resp.read(1)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").rstrip("\r")
                if line == "":
                    if cur_event is not None or cur_data:
                        text = "\n".join(cur_data)
                        try:
                            data = json.loads(text) if text.strip() else {}
                        except Exception:
                            data = {"_raw": text}
                        events.append((cur_event or "message", data))
                        if cur_event == "stream_end":
                            return events
                    cur_event, cur_data = None, []
                elif line.startswith(":"):
                    continue
                elif line.startswith("event:"):
                    cur_event = line[6:].strip()
                elif line.startswith("data:"):
                    cur_data.append(line[5:].lstrip())
    return events


# ── Fake Sensei ───────────────────────────────────────────────────────────
def sse_bytes(script):
    out = []
    for item in script:
        if item[0] == "close":
            return b"".join(out), True
        name, payload = item
        out.append(f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode())
    return b"".join(out), False


class FakeSensei:
    """Scripted /agui/run SSE + /chat/continue JSON on a loopback port."""

    def __init__(self, port: int = 0):
        self.agui_script: list = []
        self.continue_script: list = []
        self.requests: list = []
        self.continue_used: list = []
        self.execute_used: list = []
        self.execute_result: dict = {
            "ok": True,
            "action_id": "",
            "verdict": "approved",
            "result": "success",
            "final_state": {
                "status": "success",
                "executed": True,
                "observed_text": "fake-run-output",
                "exit_code": 0,
            },
        }
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _read_json(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    return json.loads(raw.decode() or "{}")
                except Exception:
                    return {"_raw": raw.decode("utf-8", "replace")}

            def do_POST(self):
                body = self._read_json()
                with fake._lock:
                    fake.requests.append((self.path, body))
                    if self.path == "/chat/continue":
                        idx = 0
                        if fake.continue_script:
                            idx = min(
                                len(fake.continue_used), len(fake.continue_script) - 1
                            )
                            resp = dict(fake.continue_script[idx])
                        else:
                            resp = {
                                "reply": "",
                                "actions": [],
                                "blocked_actions": [],
                                "done": True,
                                "turn_id": "t-x",
                            }
                        fake.continue_used.append(body)
                    elif self.path == "/chat/execute-approved":
                        resp = dict(fake.execute_result)
                        resp["action_id"] = body.get("action_id")
                        fake.execute_used.append(body)
                    else:
                        resp = None
                if self.path == "/agui/run":
                    payload, close = sse_bytes(fake.agui_script)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    try:
                        for i in range(0, len(payload), 64):
                            self.wfile.write(payload[i : i + 64])
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return  # "close" scripts just end here: dropped connection
                if self.path == "/chat/continue":
                    raw = json.dumps(resp).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    try:
                        self.wfile.write(raw)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                if self.path == "/chat/execute-approved":
                    raw = json.dumps(resp).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    try:
                        self.wfile.write(raw)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                self.send_response(404)
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass
        self._thread.join(timeout=5)

    def reset(self):
        with self._lock:
            self.agui_script = []
            self.continue_script = []
            self.requests = []
            self.continue_used = []
            self.execute_used = []
            self.execute_result = {
                "ok": True,
                "action_id": "",
                "verdict": "approved",
                "result": "success",
                "final_state": {
                    "status": "success",
                    "executed": True,
                    "observed_text": "fake-run-output",
                    "exit_code": 0,
                },
            }

    def agui_bodies(self):
        with self._lock:
            return [b for p, b in self.requests if p == "/agui/run"]

    def continue_bodies(self):
        with self._lock:
            return list(self.continue_used)

    def execution_bodies(self):
        with self._lock:
            return list(self.execute_used)


# ── Private fork server with the Sensei backend ───────────────────────────
def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_CRED_PREFIXES = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "GOOGLE_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "DEEPSEEK_API_KEY",
    "XIAOMI_API_KEY",
    "XAI_API_KEY",
    "MISTRAL_API_KEY",
    "OLLAMA_API_KEY",
    "GROQ_API_KEY",
    "TOGETHER_API_KEY",
    "PERPLEXITY_API_KEY",
    "CEREBRAS_API_KEY",
    "COHERE_API_KEY",
    "FIREWORKS_API_KEY",
    "NOUS_API_KEY",
    "NOVITA_API_KEY",
    "TENCENT_API_KEY",
    "BIGMODEL_API_KEY",
    "GLM_API_KEY",
    "STEPFUN_API_KEY",
    "MINIMAX_API_KEY",
    "LM_API_KEY",
    "LMSTUDIO_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_PROFILE",
    "AWS_BEARER_TOKEN_BEDROCK",
    "TELEGRAM_BOT_TOKEN",
    "DISCORD_BOT_TOKEN",
    "SLACK_BOT_TOKEN",
    "FIRECRAWL_API_KEY",
    "FAL_KEY",
    "TAVILY_API_KEY",
    "SERPER_API_KEY",
    "BRAVE_API_KEY",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "MEM0_API_KEY",
    "HONCHO_API_KEY",
    "SUPERMEMORY_API_KEY",
)


@pytest.fixture(scope="module")
def sensei_env(tmp_path_factory):
    """One fake Sensei + one REAL fork server (Sensei backend) per module.

    The fake URL is baked into the server's environment at boot because the
    adapter reads MASTER_AI_SENSEI_URL per turn in the server process.
    """
    fake = FakeSensei(port=_free_port()).start()
    state_dir = tmp_path_factory.mktemp("sensei-adapter-state")
    port = _free_port()
    env = dict(os.environ)
    for key in list(env):
        if any(key.startswith(p) for p in _CRED_PREFIXES):
            del env[key]
    for m in ("HERMES_MODEL", "OPENAI_MODEL", "LLM_MODEL"):
        env.pop(m, None)
    env.update(
        {
            "HOME": str(state_dir),
            "HERMES_HOME": str(state_dir),
            "HERMES_BASE_HOME": str(state_dir),
            "HERMES_CONFIG_PATH": str(state_dir / "config.yaml"),
            "HERMES_WEBUI_STATE_DIR": str(state_dir),
            "HERMES_WEBUI_AGENT_DIR": STUB_AGENT_DIR,
            "HERMES_WEBUI_HOST": "127.0.0.1",
            "HERMES_WEBUI_PORT": str(port),
            "HERMES_WEBUI_PASSWORD": "",
            "HERMES_WEBUI_TEST_SKIP_SITE": "1",
            "HERMES_WEBUI_TEST_NETWORK_BLOCK": "1",
            "HERMES_WEBUI_DEFAULT_MODEL": "openai/gpt-5.4-mini",
            "HERMES_WEBUI_DEFAULT_WORKSPACE": str(state_dir),
            "AWS_EC2_METADATA_DISABLED": "true",
            "MASTER_AI_CHAT_BACKEND": "sensei",
            "MASTER_AI_SENSEI_URL": fake.url,
        }
    )
    proc = subprocess.Popen(
        [sys.executable, str(REPO_ROOT / "server.py")],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(90):
            try:
                data, status = http_get(base, "/health", timeout=5)
                if status == 200:
                    break
            except Exception:
                pass
            if proc.poll() is not None:
                raise RuntimeError("sensei test server died during boot")
            time.sleep(1)
        else:
            raise RuntimeError("sensei test server did not boot")
        yield base, fake
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        fake.stop()


@pytest.fixture()
def sensei_server(sensei_env):
    base, _ = sensei_env
    return base


@pytest.fixture()
def fake(sensei_env):
    _, fake = sensei_env
    fake.reset()
    return fake


def make_session(base):
    data, status = http_post(base, "/api/session/new", {})
    assert status == 200, data
    return data["session"]["session_id"]


def start_chat(base, sid, message):
    data, status = http_post(
        base, "/api/chat/start", {"session_id": sid, "message": message}, timeout=120
    )
    assert status == 200, data
    return data["stream_id"]


def run_script(base, fake, sid, message, script, continue_script=None):
    """Point the fake at a script, start a chat, return collected stream."""
    fake.agui_script = script
    fake.continue_script = continue_script or []
    stream_id = start_chat(base, sid, message)
    return stream_id, read_sse_events(base, stream_id)


def events_of(events, name):
    return [d for e, d in events if e == name]


# ── Plain reply + request contract ──────────────────────────────────────────
def test_plain_reply_roundtrip(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "r-1", "ts": "t"}),
        ("TEXT_MESSAGE_START", {"messageId": "m-1", "role": "assistant"}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-1", "delta": "hello from sensei"}),
        ("TEXT_MESSAGE_END", {"messageId": "m-1"}),
        (
            "RUN_FINISHED",
            {
                "runId": "r-1",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 5,
                "turn_id": "t-1",
                "done": True,
                "actions": [],
            },
        ),
    ]
    _, events = run_script(base, fake, sid, "probe plain", fake.agui_script)
    # request contract: prompt + session + source reach Sensei
    bodies = fake.agui_bodies()
    assert len(bodies) == 1
    # the app adds a short where-you-are note ahead of the person's own words
    assert bodies[0].get("prompt").endswith("probe plain")
    assert bodies[0].get("prompt").startswith("[WEB APP:")
    assert bodies[0].get("session_id") == sid
    assert bodies[0].get("source") == "pupil"
    # exact stream: one token, done with Sensei meta, then stream_end
    kinds = [e for e, _ in events]
    assert kinds == ["token", "done", "stream_end"], kinds
    tokens = events_of(events, "token")
    assert tokens[0]["text"] == "hello from sensei"
    done = events_of(events, "done")[0]
    assert done["sensei_route"] == "local"
    assert done["sensei_model"] == "sensei-test"
    assert done["stream_id"]
    assert events_of(events, "stream_end")[0]["session_id"] == sid
    # no continuation for a terminal turn
    assert fake.continue_bodies() == []


# ── Tool calls are display-only ─────────────────────────────────────────────
def test_tool_call_displayed_never_executed(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-2", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-1", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-1",
                "args": {
                    "id": "a-1",
                    "kind": "RUN",
                    "target": "echo hi",
                    "status": "planned",
                    "executed": False,
                },
            },
        ),
        ("TOOL_CALL_RESULT", {"toolCallId": "tc-1", "result": None}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-2", "delta": "ran it"}),
        (
            "RUN_FINISHED",
            {
                "runId": "r-2",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 6,
                "turn_id": "t-2",
                "done": True,
            },
        ),
    ]
    _, events = run_script(base, fake, sid, "probe tool", script)
    kinds = [e for e, _ in events]
    assert kinds == ["tool", "tool_complete", "token", "done", "stream_end"], kinds
    tool = events_of(events, "tool")[0]
    assert tool["name"] == "RUN" and tool["target"] == "echo hi"
    assert tool["tid"] == "tc-1"
    complete = events_of(events, "tool_complete")[0]
    assert complete["tid"] == "tc-1" and complete["is_error"] is False
    assert fake.continue_bodies() == []


def test_server_executed_result_displayed_no_approval(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-3", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-9", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-9",
                "args": {
                    "id": "a-9",
                    "kind": "RUN",
                    "target": "echo hi",
                    "status": "success",
                    "executed": True,
                    "observed_text": "hi",
                },
            },
        ),
        ("TOOL_CALL_RESULT", {"toolCallId": "tc-9", "result": None}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-3", "delta": "server ran it"}),
        (
            "RUN_FINISHED",
            {
                "runId": "r-3",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 7,
                "turn_id": "t-3",
                "done": True,
            },
        ),
    ]
    _, events = run_script(base, fake, sid, "probe executed", script)
    kinds = [e for e, _ in events]
    assert kinds == ["tool", "tool_complete", "token", "done", "stream_end"], kinds
    complete = events_of(events, "tool_complete")[0]
    assert complete["is_error"] is False
    # executed server-side: no approval card may appear
    assert events_of(events, "approval") == []
    pending, _ = http_get(base, f"/api/approval/pending?session_id={sid}")
    assert pending["pending"] is None and pending["pending_count"] == 0
    assert fake.continue_bodies() == []


# ── Approvals through the real respond path ────────────────────────────────
def wait_pending(base, sid, timeout_s=60):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        data, _ = http_get(base, f"/api/approval/pending?session_id={sid}")
        if data.get("pending"):
            return data["pending"]
        time.sleep(0.5)
    raise AssertionError(f"no approval card appeared for session {sid}")


def collect_async(base, stream_id, box):
    box.extend(read_sse_events(base, stream_id))


def test_approval_approve_continues_once(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    fake.execute_result["final_state"]["observed_text"] = "approval-e2e-output"
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "r-4", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-4", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-4",
                "args": {
                    "id": "a-1",
                    "kind": "RUN",
                    "target": "rm -rf /tmp/x",
                    "status": "waiting_for_approval",
                    "requires_confirm": True,
                    "executed": False,
                },
            },
        ),
        (
            "RUN_FINISHED",
            {
                "runId": "r-4",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 8,
                "turn_id": "t-4",
                "done": False,
            },
        ),
    ]
    fake.continue_script = [
        {
            "reply": "done after approval",
            "route": "local",
            "model": "sensei-test",
            "latency_ms": 9,
            "actions": [],
            "blocked_actions": [],
            "turn_id": "t-5",
            "turn_root": "t-4",
            "round_num": 2,
            "done": True,
            "ts": "t",
        },
    ]
    stream_id = start_chat(base, sid, "probe approve")
    box: list = []
    reader = threading.Thread(
        target=collect_async, args=(base, stream_id, box), daemon=True
    )
    reader.start()
    try:
        entry = wait_pending(base, sid)
        assert entry["approval_id"]
        # the card describes the Sensei action, and the stream carried it too
        assert "RUN" in (entry.get("command") or "") or "RUN" in (
            entry.get("description") or ""
        )
        data, status = http_post(
            base,
            "/api/approval/respond",
            {
                "session_id": sid,
                "approval_id": entry["approval_id"],
                "choice": "once",
            },
        )
        assert status == 200 and data.get("ok"), data
    finally:
        reader.join(timeout=120)
    events = box
    kinds = [e for e, _ in events]
    assert "approval" in kinds, kinds
    assert kinds[-2:] == ["done", "stream_end"], kinds
    # The fake upstream recorded one Sensei-executor request before continue.
    executions = fake.execution_bodies()
    assert len(executions) == 1, executions
    assert executions[0]["parent_turn_id"] == "t-4", executions
    assert executions[0]["action_id"] == "a-1", executions
    assert executions[0]["session_id"] == sid, executions
    assert executions[0]["verdict"] == "approved", executions

    # Exactly one /chat/continue carries the real result and parent turn.
    bodies = fake.continue_bodies()
    assert len(bodies) == 1, bodies
    cont = bodies[0]
    assert cont["parent_turn_id"] == "t-4", cont
    assert cont["prompt"] == "continue"
    assert len(cont["action_results"]) == 1
    ar = cont["action_results"][0]
    assert ar["action_id"] == "a-1" and ar["verdict"] == "approved", ar
    assert set(ar) >= {"action_id", "verdict", "result", "final_state", "action"}
    assert ar["result"] == "success", ar
    assert ar["final_state"]["executed"] is True, ar
    assert ar["final_state"]["observed_text"] == "approval-e2e-output", ar
    # the continuation reply reached the transcript
    texts = [d.get("text", "") for d in events_of(events, "token")]
    assert any("done after approval" in t for t in texts), texts
    completes = events_of(events, "tool_complete")
    assert len(completes) == 1, completes
    assert completes[0]["result"] == "success", completes
    assert completes[0]["output"] == "approval-e2e-output", completes


def test_approval_deny_stops_no_continue(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "r-5", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-5", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-5",
                "args": {
                    "id": "a-2",
                    "kind": "RUN",
                    "target": "rm -rf /tmp/x",
                    "status": "waiting_for_approval",
                    "requires_confirm": True,
                    "executed": False,
                },
            },
        ),
        (
            "RUN_FINISHED",
            {
                "runId": "r-5",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 8,
                "turn_id": "t-6",
                "done": False,
            },
        ),
    ]
    stream_id = start_chat(base, sid, "probe deny")
    box: list = []
    reader = threading.Thread(
        target=collect_async, args=(base, stream_id, box), daemon=True
    )
    reader.start()
    try:
        entry = wait_pending(base, sid)
        data, status = http_post(
            base,
            "/api/approval/respond",
            {
                "session_id": sid,
                "approval_id": entry["approval_id"],
                "choice": "deny",
            },
        )
        assert status == 200 and data.get("ok"), data
    finally:
        reader.join(timeout=120)
    events = box
    kinds = [e for e, _ in events]
    assert "approval" in kinds and kinds[-2:] == ["done", "stream_end"], kinds
    assert fake.continue_bodies() == []
    assert fake.execution_bodies() == []
    done = events_of(events, "done")[0]
    assert done.get("terminal_reason") == "user_denied", done


def test_blocked_custom_becomes_approval(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "r-6", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-6", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-6",
                "args": {
                    "id": "a-3",
                    "kind": "RUN",
                    "target": "iptables -F",
                    "status": "planned",
                    "executed": False,
                },
            },
        ),
        (
            "CUSTOM",
            {
                "toolCallId": "tc-6",
                "blocked": True,
                "reason": "destructive without confirm",
            },
        ),
        (
            "RUN_FINISHED",
            {
                "runId": "r-6",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 8,
                "turn_id": "t-7",
                "done": False,
            },
        ),
    ]
    fake.continue_script = [
        {
            "reply": "blocked approved",
            "route": "local",
            "model": "sensei-test",
            "latency_ms": 9,
            "actions": [],
            "blocked_actions": [],
            "turn_id": "t-8",
            "done": True,
            "ts": "t",
        },
    ]
    stream_id = start_chat(base, sid, "probe blocked")
    box: list = []
    reader = threading.Thread(
        target=collect_async, args=(base, stream_id, box), daemon=True
    )
    reader.start()
    try:
        entry = wait_pending(base, sid)
        data, status = http_post(
            base,
            "/api/approval/respond",
            {
                "session_id": sid,
                "approval_id": entry["approval_id"],
                "choice": "once",
            },
        )
        assert status == 200 and data.get("ok"), data
    finally:
        reader.join(timeout=120)
    bodies = fake.continue_bodies()
    assert len(bodies) == 1 and bodies[0]["parent_turn_id"] == "t-7", bodies
    assert fake.execution_bodies() == []
    blocked_result = bodies[0]["action_results"][0]
    assert blocked_result["result"] == "blocked", blocked_result
    assert blocked_result["final_state"]["executed"] is False, blocked_result
    assert events_of(box, "approval")
    # CUSTOM closes the in-flight card as blocked, not successful, and the
    # separate approval prompt is the only way to resume it.
    tools = events_of(box, "tool")
    assert len(tools) == 1 and tools[0]["tid"] == "tc-6", tools
    completes = events_of(box, "tool_complete")
    assert len(completes) == 1 and completes[0]["is_error"] is True, completes


def test_approval_fails_closed_when_real_agui_omits_turn_id(sensei_server, fake):
    """Do not guess RUN_STARTED.runId as the /chat/continue parent ID."""
    base = sensei_server
    sid = make_session(base)
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "transport-run-id", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-missing", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-missing",
                "args": {
                    "id": "a-missing",
                    "kind": "RUN",
                    "target": "dangerous operation",
                    "status": "waiting_for_approval",
                    "requires_confirm": True,
                    "executed": False,
                },
            },
        ),
        # Regression fixture: RUN_FINISHED omitted turn_id.
        (
            "RUN_FINISHED",
            {
                "runId": "transport-run-id",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 8,
            },
        ),
    ]
    stream_id = start_chat(base, sid, "probe missing turn id")
    box: list = []
    reader = threading.Thread(
        target=collect_async, args=(base, stream_id, box), daemon=True
    )
    reader.start()
    try:
        entry = wait_pending(base, sid)
        data, status = http_post(
            base,
            "/api/approval/respond",
            {
                "session_id": sid,
                "approval_id": entry["approval_id"],
                "choice": "once",
            },
        )
        assert status == 200 and data.get("ok"), data
    finally:
        reader.join(timeout=120)
    assert fake.continue_bodies() == []
    assert fake.execution_bodies() == []
    errors = events_of(box, "apperror")
    assert errors and "no turn_id" in errors[0]["message"], box


def test_run_error_becomes_apperror(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-7", "ts": "t"}),
        ("RUN_ERROR", {"runId": "r-7", "message": "sensei exploded"}),
    ]
    _, events = run_script(base, fake, sid, "probe run-error", script)
    kinds = [e for e, _ in events]
    # apperror is terminal for the relay (SSE_RELAY_CLOSE_EVENTS)
    assert kinds == ["apperror"], kinds
    assert "sensei exploded" in events_of(events, "apperror")[0]["message"]


def test_dropped_connection_closes_stream(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-8", "ts": "t"}),
        ("close",),
    ]
    _, events = run_script(base, fake, sid, "probe drop", script)
    kinds = [e for e, _ in events]
    # dropped transport surfaces as terminal apperror, never a hang
    assert kinds == ["apperror"], kinds


# ── Kind coverage: BROWSER_* + fallback kinds ─────────────────────────────
def test_kinds_browser_and_fallback(sensei_server, fake):
    base = sensei_server
    sid = make_session(base)
    fake.agui_script = [
        ("RUN_STARTED", {"runId": "r-9", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-b", "toolCallName": "BROWSER_NAV"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-b",
                "args": {
                    "id": "a-b",
                    "kind": "BROWSER_NAV",
                    "target": "https://example.com",
                    "status": "waiting_for_approval",
                    "requires_confirm": True,
                    "executed": False,
                },
            },
        ),
        ("TOOL_CALL_START", {"toolCallId": "tc-e", "toolCallName": "SEND_EMAIL"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-e",
                "args": {
                    "id": "a-e",
                    "kind": "SEND_EMAIL",
                    "target": "boss@example.com",
                    "status": "planned",
                    "executed": False,
                },
            },
        ),
        ("TOOL_CALL_START", {"toolCallId": "tc-d", "toolCallName": "DONE"}),
        (
            "TOOL_CALL_ARGS",
            {
                "toolCallId": "tc-d",
                "args": {
                    "id": "a-d",
                    "kind": "DONE",
                    "target": "wrap up",
                    "status": "planned",
                    "executed": False,
                },
            },
        ),
        (
            "RUN_FINISHED",
            {
                "runId": "r-9",
                "route": "local",
                "model": "sensei-test",
                "latency_ms": 8,
                "turn_id": "t-9",
                "done": False,
            },
        ),
    ]
    fake.continue_script = [
        {
            "reply": "browser approved",
            "route": "local",
            "model": "sensei-test",
            "latency_ms": 9,
            "actions": [],
            "blocked_actions": [],
            "turn_id": "t-10",
            "done": True,
            "ts": "t",
        },
    ]
    stream_id = start_chat(base, sid, "probe kinds")
    box: list = []
    reader = threading.Thread(
        target=collect_async, args=(base, stream_id, box), daemon=True
    )
    reader.start()
    try:
        entry = wait_pending(base, sid)
        # only the BROWSER_NAV action raises a card; fallback kinds display
        data, status = http_post(
            base,
            "/api/approval/respond",
            {
                "session_id": sid,
                "approval_id": entry["approval_id"],
                "choice": "once",
            },
        )
        assert status == 200 and data.get("ok"), data
    finally:
        reader.join(timeout=120)
    bodies = fake.continue_bodies()
    assert len(bodies) == 1, bodies
    assert bodies[0]["action_results"][0]["action_id"] == "a-b"
    assert bodies[0]["action_results"][0]["verdict"] == "approved"
    kinds = [e for e, _ in box]
    tools = [d for e, d in box if e == "tool"]
    tool_kinds = {t["name"] for t in tools}
    # fallback kinds render as display-only tool cards, never cards
    assert {"SEND_EMAIL", "DONE"} <= tool_kinds, tool_kinds
    completes = [d for e, d in box if e == "tool_complete"]
    assert all(c["is_error"] is False for c in completes)
    assert kinds[-2:] == ["done", "stream_end"], kinds


# ── Backend flag ──────────────────────────────────────────────────────────
def test_backend_flag_defaults_off(monkeypatch):
    import api.sensei_adapter as sa

    monkeypatch.delenv("MASTER_AI_CHAT_BACKEND", raising=False)
    assert sa.sensei_backend_enabled() is False
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "sensei")
    assert sa.sensei_backend_enabled() is True
    monkeypatch.setenv("MASTER_AI_CHAT_BACKEND", "SENSEI")
    assert sa.sensei_backend_enabled() is True


# ── Unit: SSE frame parser (real socketpair, real parser) ─────────────────
def test_iter_sse_frames_parses_real_stream():
    from api.sensei_adapter import iter_sse_frames

    reader, writer = socket.socketpair()
    try:
        writer.sendall(
            b": heartbeat\n"
            b"event: RUN_STARTED\n"
            b'data: {"runId": "r"}\n'
            b"\n"
            b"event: TEXT_MESSAGE_CONTENT\n"
            b'data: {"delta": "a"}\n'
            b'data: {"delta": "b"}\n'
            b"\n"
        )
        writer.close()
        frames = list(iter_sse_frames(reader.makefile("rb")))
    finally:
        reader.close()
    assert frames[0] == ("RUN_STARTED", '{"runId": "r"}')
    assert frames[1][0] == "TEXT_MESSAGE_CONTENT"
    assert "a" in frames[1][1] and "b" in frames[1][1]


# ── Unit: translator mapping (real translation code, fake put) ────────────
def _translator():
    from api.sensei_adapter import SenseiEventTranslator

    seen: list = []
    tr = SenseiEventTranslator(lambda e, d: seen.append((e, d)))
    return tr, seen


def test_translator_collects_args_and_emits_cards():
    tr, seen = _translator()
    tr.on_tool_call_start({"toolCallId": "x", "toolCallName": "RUN"})
    action = {
        "id": "a",
        "kind": "RUN",
        "target": "echo hi",
        "status": "planned",
        "executed": False,
    }
    tr.on_tool_call_args({"toolCallId": "x", "args": action})
    tr.on_text_content({"delta": "hi"})
    assert tr.reply_text == "hi"
    assert tr.final_actions({}) == [action]
    kinds = [e for e, _ in seen]
    assert kinds == ["tool", "token"]
    assert seen[0][1]["tid"] == "x"


def test_translator_server_executed_vs_waiting():
    from api.sensei_adapter import approval_needed, server_executed

    executed = {
        "kind": "RUN",
        "status": "success",
        "executed": True,
        "observed_text": "hi",
    }
    waiting = {
        "kind": "RUN",
        "status": "waiting_for_approval",
        "requires_confirm": True,
    }
    planned = {"kind": "RUN", "status": "planned"}
    assert server_executed(executed) and not approval_needed(executed)
    assert approval_needed(waiting) and not server_executed(waiting)
    assert not approval_needed(planned) and not server_executed(planned)
    assert approval_needed({"requires_confirmation": True})
    assert approval_needed({"requires_confirm": True})


def test_translator_blocked_merges_buffered_args():
    from api.sensei_adapter import SenseiChatAdapter

    tr, _ = _translator()
    tr.on_tool_call_args(
        {
            "toolCallId": "z",
            "args": {
                "id": "a-z",
                "kind": "CREATE",
                "target": "note.txt",
                "status": "planned",
            },
        }
    )
    tr.on_custom_blocked({"toolCallId": "z", "blocked": True, "reason": "needs eyes"})
    adapter = SenseiChatAdapter(base_url="http://127.0.0.1:1")
    cands = adapter._blocked_to_actions(tr)
    assert len(cands) == 1
    cand = cands[0]
    assert cand["kind"] == "CREATE" and cand["target"] == "note.txt"
    assert cand["status"] == "waiting_for_approval"
    assert cand["executed"] is False and cand["blocked"] is True
    assert cand["block_reason"] == "needs eyes"


def test_round_cap_tells_the_person_instead_of_stopping_silently(sensei_server, fake):
    """A turn that never finishes must end with a visible note, not a blank stop."""
    base = sensei_server
    sid = make_session(base)
    unfinished = {
        "reply": "still working",
        "actions": [],
        "blocked_actions": [],
        "done": False,
        "turn_id": "t-1",
    }
    script = [
        ("RUN_STARTED", {"runId": "r-1", "ts": "t"}),
        ("TEXT_MESSAGE_START", {"messageId": "m-1", "role": "assistant"}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-1", "delta": "looking"}),
        ("TEXT_MESSAGE_END", {"messageId": "m-1"}),
        ("RUN_FINISHED", {"runId": "r-1", "turn_id": "t-1", "done": False, "actions": []}),
    ]
    _, events = run_script(base, fake, sid, "never ends", script, [unfinished])
    text = "".join(d["text"] for d in events_of(events, "token"))
    from api.sensei_adapter import MAX_ROUNDS

    assert f"I used all {MAX_ROUNDS} steps" in text
    assert "continue" in text.split("I used all")[-1]
    done = events_of(events, "done")[-1]
    assert done["terminal_reason"] == "round_budget_exceeded"
    assert len(fake.continue_bodies()) == MAX_ROUNDS


def test_server_run_command_gets_a_second_round_so_the_model_can_answer(sensei_server, fake):
    """Sensei runs a command itself and reports done:false; the app must send
    /chat/continue so the model can read the output and give the answer."""
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-1", "ts": "t"}),
        ("TEXT_MESSAGE_START", {"messageId": "m-1", "role": "assistant"}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-1", "delta": "Let me look."}),
        ("TEXT_MESSAGE_END", {"messageId": "m-1"}),
        ("RUN_FINISHED", {"runId": "r-1", "turn_id": "t-1", "done": False,
                          "terminal_reason": "server_progressed", "actions": []}),
    ]
    final = {"reply": "There are three cards.", "actions": [], "blocked_actions": [],
             "done": True, "turn_id": "t-1", "terminal_reason": "no_actions"}
    _, events = run_script(base, fake, sid, "how many cards?", script, [final])
    text = "".join(d["text"] for d in events_of(events, "token"))
    assert "There are three cards." in text
    assert len(fake.continue_bodies()) == 1
    assert fake.continue_bodies()[0]["action_results"] == []
    assert events_of(events, "done")[-1].get("terminal_reason") != "round_budget_exceeded"


def _plain_script(text, n):
    return [
        ("RUN_STARTED", {"runId": f"r-{n}", "ts": "t"}),
        ("TEXT_MESSAGE_START", {"messageId": f"m-{n}", "role": "assistant"}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": f"m-{n}", "delta": text}),
        ("TEXT_MESSAGE_END", {"messageId": f"m-{n}"}),
        (
            "RUN_FINISHED",
            {"runId": f"r-{n}", "route": "local", "model": "sensei-test", "latency_ms": 5,
             "turn_id": f"t-{n}", "done": True, "actions": []},
        ),
    ]


def test_each_message_carries_the_saved_conversation(sensei_server, fake):
    """2026-12-19: Sensei's server forgot web chats on restart and after 24
    messages; the app now sends the chat it saved, so nothing is lost."""
    base = sensei_server
    sid = make_session(base)
    run_script(base, fake, sid, "My dog is called Rex.", _plain_script("Nice name.", 1))
    run_script(base, fake, sid, "What is my dog called?", _plain_script("Rex.", 2))
    bodies = fake.agui_bodies()
    assert bodies[0]["history"] == []
    assert bodies[1]["history"] == [
        {"role": "user", "content": "My dog is called Rex."},
        {"role": "assistant", "content": "Nice name."},
    ]
    assert bodies[1]["prompt"].endswith("What is my dog called?")


def test_tool_cards_are_saved_with_the_reply(sensei_server, fake):
    """2026-12-19: Sensei's tool steps showed live, but only the reply text
    was saved, so the cards vanished when the turn ended and after a reload.
    The finished chat now carries them in session.tool_calls, tied to the
    reply they belong to, the same shape the bundled agent saves."""
    base = sensei_server
    sid = make_session(base)
    script = [
        ("RUN_STARTED", {"runId": "r-tc", "ts": "t"}),
        ("TOOL_CALL_START", {"toolCallId": "tc-keep", "toolCallName": "RUN"}),
        (
            "TOOL_CALL_ARGS",
            {"toolCallId": "tc-keep",
             "args": {"id": "a-keep", "kind": "RUN", "target": "ls ~/workspace",
                      "status": "planned", "executed": False}},
        ),
        ("TOOL_CALL_RESULT", {"toolCallId": "tc-keep", "result": "notes.md\nplans"}),
        ("TEXT_MESSAGE_CONTENT", {"messageId": "m-tc", "delta": "Two items."}),
        (
            "RUN_FINISHED",
            {"runId": "r-tc", "route": "local", "model": "sensei-test", "latency_ms": 5,
             "turn_id": "t-tc", "done": True},
        ),
    ]
    _, events = run_script(base, fake, sid, "list my workspace", script)
    done = events_of(events, "done")[-1]
    cards = done["session"]["tool_calls"]
    assert [c["tid"] for c in cards] == ["tc-keep"]
    card = cards[0]
    assert card["name"] == "RUN"
    assert card["args"].get("target") == "ls ~/workspace"
    assert "notes.md" in card["snippet"]
    msgs = done["session"]["messages"]
    assert msgs[card["assistant_msg_idx"]]["role"] == "assistant"
    assert msgs[card["assistant_msg_idx"]]["content"] == "Two items."

    # a reload of the chat still has the card, once
    data, status = http_get(base, f"/api/session?session_id={sid}")
    assert status == 200, data
    assert [c["tid"] for c in data["session"]["tool_calls"]] == ["tc-keep"]
