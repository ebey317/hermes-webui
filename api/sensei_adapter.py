"""Sensei chat backend for the forked WebUI (Master AI app).

Activated ONLY when ``MASTER_AI_CHAT_BACKEND=sensei``. Default behaviour is
unchanged (the Hermes agent worker still handles the turn).

Role: replace the single seam where a chat turn reaches the agent. The
adapter POSTs the user message to Sensei's ``POST /agui/run`` SSE endpoint,
translates Sensei events into the fork's own ``STREAMS[stream_id]`` channel,
and parks for approval decisions through the fork's EXISTING
``/api/approval/respond`` path, continuing approved turns with Sensei's
``POST /chat/continue`` (blocking JSON, ``parent_turn_id`` + ``action_results``
of ``{action_id, verdict, result, final_state, action}``). ``RUN_FINISHED.turn_id``
from ``/agui/run`` is the continuation parent; if it is absent, the adapter
fails closed rather than guessing from ``RUN_STARTED.runId``.

Hard rules (from the Sensei cross-check of stt_server.py):
- Never execute an action locally. For an approved RUN, call Sensei's
  loopback-only ``/chat/execute-approved`` route with the parent turn/action
  IDs, then pass its cached, real result to ``/chat/continue``. Sensei resolves
  the command from its server-side proposal record and runs
  ``confirm_run()`` → ``run_command()`` → the sandbox; never use raw ``/exec``.
- Actions the server already ran (``executed: True`` / ``observed_text`` /
  ``status: success|failure|blocked``) are display-only tool cards.
- Only ``status == waiting_for_approval`` / ``requires_confirm`` /
  ``requires_confirmation`` actions (and ``CUSTOM{blocked: True}``) raise an
  approval card, via the real pending-approval store so polling, SSE and the
  respond endpoint all work unmodified.
- Session writeback of the assistant reply is intentionally NOT done here
  (open item); the pending user message is already persisted by
  ``_prepare_chat_start_session_for_stream`` before the worker starts.
"""

import json
import re as _re
import logging
import os
import socket
import threading
import urllib.error
import urllib.request
import uuid

from api.secret_redact import redact_secrets

logger = logging.getLogger(__name__)

BACKEND_ENV_VAR = "MASTER_AI_CHAT_BACKEND"
BACKEND_SENSEI_VALUE = "sensei"
SENSEI_URL_ENV_VAR = "MASTER_AI_SENSEI_URL"
SENSEI_TOKEN_ENV_VAR = "MASTER_AI_SENSEI_TOKEN"
DEFAULT_SENSEI_BASE_URL = "http://127.0.0.1:8080"

# The fork's own source label, so Sensei includes server-executed result rows
# in actions[] (stt_server.py: captured_actions = _server_results +
# _browser_only for source == "pupil"). No local execution either way.
SENSEI_SOURCE = "pupil"

# Hard cap on continuation rounds (first /agui/run + /chat/continue loops).
MAX_ROUNDS = 5

# How often the approval wait loop re-checks the stream cancel flag.
APPROVAL_POLL_SECONDS = 0.5

_APPROVAL_CHOICES = ("once", "session", "always", "deny")


def sensei_backend_enabled() -> bool:
    """True only when the operator opted in via MASTER_AI_CHAT_BACKEND=sensei."""
    return os.environ.get(BACKEND_ENV_VAR, "").strip().lower() == BACKEND_SENSEI_VALUE


def _sensei_profile_file(name: str, legacy_name: str):
    """Path of one of Sensei's per-profile files, exactly as the CLI's
    _pfile() resolves it: ~/.master_ai_profiles/<sticky profile>/<name>, or
    ~/<legacy_name> with no (or a stale) profile. None unless Sensei is the
    chat backend."""
    if not sensei_backend_enabled():
        return None
    import pwd
    from pathlib import Path

    try:
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, OSError):
        home = Path.home()
    # Sensei keeps these per profile: the sticky profile named in
    # ~/.master_ai_active_profile owns ~/.master_ai_profiles/<name>/, and only
    # with no profile does it use the legacy ~/.master_ai_* files.
    try:
        profile = (home / ".master_ai_active_profile").read_text().strip()
    except OSError:
        profile = ""
    if profile and (home / ".master_ai_profiles" / profile).is_dir():
        return home / ".master_ai_profiles" / profile / name
    return home / legacy_name


def sensei_memory_path():
    """The memory file Sensei actually uses (MASTER_AI_MEMORY_FILE wins)."""
    if not sensei_backend_enabled():
        return None
    from pathlib import Path

    override = os.environ.get("MASTER_AI_MEMORY_FILE", "").strip()
    if override:
        return Path(override).expanduser()
    return _sensei_profile_file("memory", ".master_ai_memory")


def sensei_soul_path():
    """The user's own soul.md that Sensei puts in every turn's instructions
    (2026-12-19). Backs the web app's Agent Soul panel."""
    return _sensei_profile_file("soul.md", ".master_ai_soul.md")


def sensei_user_path():
    """The user's own user.md (about themselves), read by Sensei every turn.
    Backs the web app's User Profile panel."""
    return _sensei_profile_file("user.md", ".master_ai_user.md")


HISTORY_SEND_MAX = 200  # messages; Sensei's server keeps the same number


def sensei_history_for(session_id, current_msg: str = "") -> list:
    """This chat's saved conversation as plain user/assistant turns, sent
    with each new message (2026-12-19). Sensei's server had only an
    in-memory copy, lost on every restart and cut at 24 messages, so the
    model forgot what is still on screen. The chat file the app already
    saves is the one history; nothing new is written."""
    try:
        from api.models import get_session

        messages = list(get_session(session_id).messages or [])
    except Exception:
        return []
    out = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = m.get("content")
        if isinstance(content, list):
            content = "\n".join(
                p.get("text", "")
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            )
        if isinstance(content, str) and content.strip():
            out.append({"role": m["role"], "content": content})
    # The message being sent now is not history.
    if out and out[-1]["role"] == "user" and out[-1]["content"].strip() in (current_msg or ""):
        out.pop()
    return out[-HISTORY_SEND_MAX:]


def write_sensei_memory(path, content: str) -> None:
    """Replace the memory file, keeping a timestamped copy of what was there."""
    import shutil
    import time as _t

    if path.exists():
        shutil.copy2(path, path.with_name(path.name + _t.strftime(".bak.%Y%m%d_%H%M%S")))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _sensei_base_url() -> str:
    return (
        os.environ.get(SENSEI_URL_ENV_VAR, "").strip() or DEFAULT_SENSEI_BASE_URL
    ).rstrip("/")


def _sensei_token() -> str:
    # Env only. Never read a token file here (key material stays out of code).
    return os.environ.get(SENSEI_TOKEN_ENV_VAR, "").strip()


# ── Decision recording ────────────────────────────────────────────────────
# /api/approval/respond resolves the pending entry but the choice ("once" vs
# "deny") is only echoed back to the browser, never stored. The adapter must
# learn the choice to continue or stop the Sensei turn, so it installs a thin
# recording wrapper around the REAL api.routes._resolve_approval_legacy (called
# by _handle_approval_respond on the default path). The wrapper delegates
# everything and only records choices for approval_ids the adapter registered.
_DECISIONS: dict = {}
_DECISION_EVENTS: dict = {}
_DECISIONS_LOCK = threading.Lock()
_RECORDER_INSTALLED = False
_RECORDER_LOCK = threading.Lock()


def _decision_key(session_id: str, approval_id: str) -> tuple[str, str]:
    return (str(session_id or ""), str(approval_id or ""))


def register_approval_waiter(session_id: str, approval_id: str) -> threading.Event:
    """Create (or reuse) the event the adapter waits on for one approval."""
    key = _decision_key(session_id, approval_id)
    with _DECISIONS_LOCK:
        evt = _DECISION_EVENTS.get(key)
        if evt is None:
            evt = threading.Event()
            _DECISION_EVENTS[key] = evt
        return evt


def take_decision(session_id: str, approval_id: str) -> str | None:
    """Return and forget the recorded choice for one approval, if any."""
    key = _decision_key(session_id, approval_id)
    with _DECISIONS_LOCK:
        choice = _DECISIONS.pop(key, None)
        _DECISION_EVENTS.pop(key, None)
        return choice


def install_decision_recorder() -> None:
    """Wrap api.routes._resolve_approval_legacy once; delegates to the real one."""
    global _RECORDER_INSTALLED
    with _RECORDER_LOCK:
        if _RECORDER_INSTALLED:
            return
        import api.routes as _routes

        _real = _routes._resolve_approval_legacy

        def _recording(
            sid: str, approval_id: str, choice: str, run_id: str = ""
        ) -> bool:
            ok = _real(sid, approval_id, choice, run_id)
            if ok and choice in _APPROVAL_CHOICES and approval_id:
                key = _decision_key(sid, approval_id)
                with _DECISIONS_LOCK:
                    # Only record approvals the adapter is actually waiting on;
                    # never absorb unrelated Hermes-agent approvals.
                    if key in _DECISION_EVENTS:
                        _DECISIONS[key] = choice
                        _DECISION_EVENTS[key].set()
            return ok

        _routes._resolve_approval_legacy = _recording  # type: ignore[assignment]
        _RECORDER_INSTALLED = True


def uninstall_decision_recorder() -> None:
    """Restore the original resolver (tests only)."""
    global _RECORDER_INSTALLED
    with _RECORDER_LOCK:
        if not _RECORDER_INSTALLED:
            return
        import api.routes as _routes

        _real = getattr(_routes._resolve_approval_legacy, "__wrapped__", None)
        _wrapped = _routes._resolve_approval_legacy
        # The wrapper closes over _real; unwrap via closure.
        cells = getattr(_wrapped, "__closure__", None) or ()
        for cell in cells:
            try:
                candidate = cell.cell_contents
            except ValueError:
                continue
            if (
                callable(candidate)
                and getattr(candidate, "__name__", "") == "_resolve_approval_legacy"
            ):
                _routes._resolve_approval_legacy = candidate
                break
        else:
            if _real is not None:
                _routes._resolve_approval_legacy = _real
        _RECORDER_INSTALLED = False
    with _DECISIONS_LOCK:
        _DECISIONS.clear()
        _DECISION_EVENTS.clear()


# ── Minimal SSE reader (stdlib only) ──────────────────────────────────────
def iter_sse_frames(resp, cancel_check=None):
    """Yield (event, data_text) frames from a blocking SSE response.

    Stops at EOF. Raises the underlying socket/HTTP error to the caller.
    cancel_check, when given, is called after each socket timeout so the
    caller can abort a parked read.
    """
    event = None
    data_lines: list[str] = []
    while True:
        try:
            raw = resp.readline()
        except (socket.timeout, TimeoutError):
            if cancel_check is not None:
                cancel_check()
            continue
        if raw in (b"", ""):
            break  # EOF: server closed the stream
        try:
            line = raw.decode("utf-8", "replace")
        except Exception:
            continue
        line = line.rstrip("\r\n")
        if line == "":
            if event is not None or data_lines:
                yield (event or "message", "\n".join(data_lines))
            event, data_lines = None, []
        elif line.startswith(":"):
            continue  # heartbeat comment
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
        # id:/retry: lines are ignored (no resume on this one-shot stream)


def _json_or_text(text: str):
    try:
        return json.loads(text) if text.strip() else {}
    except Exception:
        return {"_raw": text}


# ── Event translator (pure mapping; writes through a put callable) ───────
class SenseiEventTranslator:
    """Translate one Sensei /agui/run stream into fork channel events.

    put(event, data) is ``channel.put_nowait`` bound by the caller.
    Returns structured per-round state for the approval phase.
    """

    def __init__(self, put):
        self._put = put
        self.run_id: str | None = None
        self.reply_text = ""
        # Full action dicts streamed via TOOL_CALL_ARGS (args IS the Sensei
        # action: kind/target/status/requires_confirm/id/...). This is the
        # authoritative per-action metadata — TOOL_CALL_START/RESULT carry
        # only ids. RUN_FINISHED extras override when present (tests).
        self.collected: list[dict] = []
        self.args_by_id: dict[str, dict] = {}
        self._seen_arg_ids: set[str] = set()
        # id() of action dicts already painted as live tool/tool_complete
        # cards while streaming (TOOL_CALL_ARGS/RESULT). Final display skips
        # these so a streamed action is never rendered twice.
        self._rendered: set[int] = set()
        self.blocked: list[dict] = []
        self.route: str | None = None
        self.model: str | None = None
        self.latency_ms: int | None = None
        self.turn_id: str | None = None
        self.done: bool = False
        self.terminal_reason: str | None = None
        self.run_error: dict | None = None
        self._tool_names: dict[str, str] = {}

    def _emit(self, event, data):
        try:
            self._put(event, data)
        except Exception:
            logger.debug("sensei adapter put(%s) failed", event, exc_info=True)

    # -- Sensei event handlers ------------------------------------------------
    def on_run_started(self, payload: dict):
        self.run_id = str(payload.get("runId") or "") or None

    def on_tool_call_start(self, payload: dict):
        tool_id = str(payload.get("toolCallId") or "")
        name = str(payload.get("toolCallName") or "action")
        if tool_id:
            self._tool_names[tool_id] = name

    def on_tool_call_args(self, payload: dict):
        if not isinstance(payload, dict):
            return
        tool_id = str(payload.get("toolCallId") or "")
        args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
        if tool_id and isinstance(args, dict):
            self.args_by_id[tool_id] = args
            if tool_id not in self._seen_arg_ids:
                self._seen_arg_ids.add(tool_id)
                self.collected.append(args)
        name = self._tool_names.get(tool_id, str(args.get("kind") or "action"))
        target = args.get("target") if isinstance(args, dict) else ""
        self._emit(
            "tool",
            {
                "name": name,
                "tid": tool_id,
                "target": target,
                "args": args,
                "preview": str(target or "")[:500],
            },
        )

    def on_tool_call_result(self, payload: dict):
        if not isinstance(payload, dict):
            return
        tool_id = str(payload.get("toolCallId") or "")
        name = self._tool_names.get(tool_id, "action")
        buffered = self.args_by_id.get(tool_id)
        if isinstance(buffered, dict):
            self._rendered.add(id(buffered))
        result = payload.get("result")
        self._emit(
            "tool_complete",
            {
                "tid": tool_id,
                "name": name,
                "is_error": False,
                "result": result,
            },
        )

    def on_custom_blocked(self, payload: dict):
        # The AG-UI protocol emits TOOL_CALL_ARGS before CUSTOM. Close the
        # already-painted live tool card as blocked, then let the caller raise
        # the separate approval card. Never imply it executed successfully.
        if not isinstance(payload, dict):
            return
        self.blocked.append(payload)
        tool_id = str(payload.get("toolCallId") or "")
        action = self.args_by_id.get(tool_id)
        if isinstance(action, dict):
            self._rendered.add(id(action))
        self._emit(
            "tool_complete",
            {
                "tid": tool_id,
                "name": self._tool_names.get(
                    tool_id, str((action or {}).get("kind") or "action")
                ),
                "is_error": True,
                "result": payload.get("reason") or "blocked by Sensei",
            },
        )

    def on_text_content(self, payload: dict):
        delta = clean_sensei_reply_chunk(payload.get("delta") or "")
        if delta:
            self.reply_text += str(delta)
            self._emit("token", {"text": str(delta)})

    def on_run_finished(self, payload: dict):
        self.route = payload.get("route")
        self.model = payload.get("model")
        self.latency_ms = payload.get("latency_ms")
        # turn bookkeeping comes from the /chat/continue-style result when the
        # fake or real server supplies it; harmless when absent.
        self.turn_id = payload.get("turn_id") or self.turn_id
        self.done = True

    def on_run_error(self, payload: dict):
        if isinstance(payload, dict):
            self.run_error = dict(payload)

    def final_actions(self, result: dict) -> list[dict]:
        """Canonical action list: RUN_FINISHED extras win, else streamed."""
        raw = result.get("actions") if isinstance(result, dict) else None
        if isinstance(raw, list) and raw:
            return [a for a in raw if isinstance(a, dict)]
        return list(self.collected)

    def final_blocked(self, result: dict) -> list[dict]:
        raw = result.get("blocked_actions") if isinstance(result, dict) else None
        if isinstance(raw, list) and raw:
            return [b for b in raw if isinstance(b, dict)]
        return list(self.blocked)


def approval_needed(action: dict) -> bool:
    """True when the fork must ask the user before this Sensei action."""
    if not isinstance(action, dict):
        return False
    if action.get("executed"):
        return False  # server already ran it: display only, never confirm
    status = str(action.get("status") or "")
    if status == "waiting_for_approval":
        return True
    if action.get("requires_confirm") or action.get("requires_confirmation"):
        return True
    return False


def server_executed(action: dict) -> bool:
    """True for _server_results rows (RUN/READ/... already run server-side)."""
    return bool(isinstance(action, dict) and action.get("executed"))


# ── The adapter ───────────────────────────────────────────────────────────
class SenseiChatAdapter:
    """One Sensei turn mapped onto one fork stream channel."""

    def __init__(
        self,
        base_url: str | None = None,
        source: str = SENSEI_SOURCE,
        timeout_s: float = 120.0,
    ):
        self.base_url = (base_url or _sensei_base_url()).rstrip("/")
        self.source = source
        self.timeout_s = timeout_s

    # -- HTTP -----------------------------------------------------------------
    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        token = _sensei_token()
        if token:
            headers["X-Master-AI-Token"] = token
        return headers

    def _post_json(self, path: str, body: dict, *, timeout_s: float | None = None) -> dict:
        req = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(body).encode(),
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s or self.timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8")[:500]
            except Exception:
                detail = ""
            raise RuntimeError(f"sensei {path} HTTP {e.code}: {detail}") from e

    def _open_agui_run(self, body: dict):
        req = urllib.request.Request(
            self.base_url + "/agui/run",
            data=json.dumps(body).encode(),
            headers=self._headers(),
            method="POST",
        )
        # urlopen timeout applies to connect AND each blocking read.
        return urllib.request.urlopen(req, timeout=self.timeout_s)

    # -- stream plumbing --------------------------------------------------------
    def _cancelled(self, stream_id: str) -> bool:
        try:
            from api.config import CANCEL_FLAGS
        except Exception:
            return False
        flag = CANCEL_FLAGS.get(stream_id)
        try:
            return bool(flag is not None and flag.is_set())
        except Exception:
            return False

    def _put_factory(self, stream_id: str):
        from api.config import peek_stream

        channel = peek_stream(stream_id)

        def put(event, data):
            if channel is None:
                raise RuntimeError("stream channel gone")
            channel.put_nowait((event, data))

        return put

    def _accumulate_token(self, stream_id: str, text: str):
        try:
            from api.config import STREAM_PARTIAL_TEXT, STREAMS_LOCK
        except Exception:
            return
        try:
            with STREAMS_LOCK:
                STREAM_PARTIAL_TEXT[stream_id] = (
                    STREAM_PARTIAL_TEXT.get(stream_id, "") + text
                )
        except Exception:
            pass

    # -- main entry (runs in the worker thread _start_run spawns) --------------
    def start_run(
        self,
        *,
        session_id: str,
        msg: str,
        model: str,
        model_provider,
        workspace: str,
        stream_id: str,
        attachments=None,
        profile: str = "default",
    ) -> None:
        from api.config import STREAM_PARTIAL_TEXT, STREAMS_LOCK

        install_decision_recorder()
        self._replies = []
        self._answering_model = ""
        try:
            with STREAMS_LOCK:
                STREAM_PARTIAL_TEXT.setdefault(stream_id, "")
        except Exception:
            pass
        self._tool_records = []
        put = _recording_put(self._put_factory(stream_id), self._tool_records)

        def emit(event, data):
            try:
                put(event, data)
            except Exception as e:
                raise _StreamGone() from e

        try:
            self._run_turns(
                session_id=session_id, msg=msg, stream_id=stream_id, put=put, emit=emit
            )
            persist_sensei_turn(
                session_id,
                "\n\n".join(r for r in self._replies if r),
                model=self._answering_model,
                tool_calls=self._tool_records,
            )
        except _StreamGone:
            logger.debug("sensei adapter: stream %s gone, stopping", stream_id)
        except _SenseiAbort as abort:
            # apperror is terminal for the SSE relay
            # (SSE_RELAY_CLOSE_EVENTS): no stream_end follows.
            emit("apperror", {"message": str(abort), "code": abort.code})
        except Exception as e:  # never hang the EventSource
            logger.exception("sensei adapter turn failed for stream %s", stream_id)
            try:
                emit("apperror", {"message": f"sensei backend error: {e}"})
            except _StreamGone:
                pass

    # -- turn loop ----------------------------------------------------------------
    def _run_turns(self, *, session_id, msg, stream_id, put, emit) -> None:
        first_body = {
            "prompt": msg,
            "session_id": session_id,
            "source": self.source,
            "history": sensei_history_for(session_id, msg),
        }
        turn_id: str | None = None
        result: dict | None = None
        for _round in range(MAX_ROUNDS):
            if self._cancelled(stream_id):
                emit(
                    "cancel",
                    {
                        "message": "Cancelled by user",
                        "type": "cancelled",
                        "status": "cancelled",
                    },
                )
                return
            translator = SenseiEventTranslator(put)
            if _round == 0:
                result = self._read_agui_run(first_body, translator, stream_id, emit)
                if result is None:  # transport died mid-stream
                    raise _SenseiAbort(
                        "sensei closed the stream mid-turn", code="stream_closed"
                    )
                turn_id = result.get("turn_id") or turn_id
                if translator.run_error is not None:
                    err = translator.run_error
                    raise _SenseiAbort(
                        str(err.get("message") or "sensei run failed"),
                        code=str(err.get("code") or "run_error"),
                    )
            assert result is not None  # set by round 0 or the previous continue
            reply = clean_sensei_reply(
                str(result.get("reply") or translator.reply_text or "")
            )
            self._replies.append(reply)
            self._answering_model = str(translator.model or result.get("model") or "") or self._answering_model
            # Round 0's /agui/run SSE already streamed the reply as token(s);
            # blocking-shape results (continue rounds, tests) still need one.
            if reply and not translator.reply_text:
                translator.reply_text = reply
                emit("token", {"text": reply})
                self._accumulate_token(stream_id, reply)
            actions = translator.final_actions(result)
            self._emit_action_cards(translator, actions, emit)
            # Approval phase: every needs-approval action becomes one card,
            # decided through the REAL respond path, then ONE /chat/continue.
            pending = [a for a in actions if approval_needed(a)]
            pending.extend(self._blocked_to_actions(translator))
            if not pending and (result.get("done") is not False or not turn_id):
                self._finish(
                    session_id, stream_id, translator, result, emit, terminal_note=None
                )
                return
            if pending:
                decisions = self._await_decisions(
                    session_id, stream_id, pending, translator, emit, put
                )
            else:
                # Sensei ran a command or read a file itself and left the turn
                # open on purpose (done: false) so the model can read the output
                # and answer. Without this next round the chat stopped right
                # after the command line (2026-12-18).
                decisions = []
            if decisions is None:  # cancelled while parked
                emit(
                    "cancel",
                    {
                        "message": "Cancelled by user",
                        "type": "cancelled",
                        "status": "cancelled",
                    },
                )
                return
            any_approved = any(
                choice in ("once", "session", "always") for _action, choice in decisions
            )
            if decisions and not any_approved:
                self._finish(
                    session_id,
                    stream_id,
                    translator,
                    result,
                    emit,
                    terminal_note="user_denied",
                )
                return
            if not turn_id:
                raise _SenseiAbort(
                    "sensei turn has no turn_id; cannot continue", code="no_turn_id"
                )

            verdicts = []
            for action, choice in decisions:
                approved = choice in ("once", "session", "always")
                action_result = {
                    "action_id": action.get("id"),
                    "verdict": "approved" if approved else "denied",
                    "result": None,
                    "final_state": None,
                    "action": action,
                }
                if approved and str(action.get("kind") or "").upper() == "RUN":
                    if action.get("blocked"):
                        # Sensei surfaced this action as blocked by its own
                        # policy. A UI approval cannot override that decision.
                        action_result["result"] = "blocked"
                        action_result["final_state"] = {
                            "status": "blocked",
                            "executed": False,
                            "observed_text": str(
                                action.get("block_reason")
                                or "Sensei safety checks refused this command."
                            )[:4000],
                        }
                    else:
                        if self._cancelled(stream_id):
                            emit(
                                "cancel",
                                {
                                    "message": "Cancelled by user",
                                    "type": "cancelled",
                                    "status": "cancelled",
                                },
                            )
                            return
                        action_id = str(action.get("id") or "").strip()
                        if not action_id:
                            raise _SenseiAbort(
                                "approved RUN has no action_id; refusing to execute",
                                code="no_action_id",
                            )
                        try:
                            execution = self._post_json(
                                "/chat/execute-approved",
                                {
                                    "parent_turn_id": turn_id,
                                    "action_id": action_id,
                                    "session_id": session_id,
                                    "verdict": "approved",
                                },
                                timeout_s=max(self.timeout_s, 430.0),
                            )
                        except Exception as e:
                            raise _SenseiAbort(
                                f"sensei approved-action executor failed: {e}",
                                code="approved_action_failed",
                            ) from e
                        final_state = execution.get("final_state")
                        if (
                            execution.get("ok") is not True
                            or execution.get("action_id") != action_id
                            or execution.get("result") not in ("success", "failure", "blocked")
                            or not isinstance(final_state, dict)
                        ):
                            raise _SenseiAbort(
                                "sensei approved-action executor returned an invalid result",
                                code="bad_approved_action_result",
                            )
                        action_result["result"] = execution["result"]
                        action_result["final_state"] = final_state
                state_for_event = action_result.get("final_state")
                if (
                    approved
                    and str(action.get("kind") or "").upper() == "RUN"
                    and isinstance(state_for_event, dict)
                    and state_for_event.get("executed") is True
                ):
                    final_state = state_for_event
                    tid = self._tool_call_id(translator, action)
                    emit(
                        "tool",
                        {
                            "name": "RUN",
                            "tid": tid,
                            "target": str(action.get("target") or ""),
                            "args": action,
                            "preview": str(action.get("target") or "")[:500],
                        },
                    )
                    emit(
                        "tool_complete",
                        {
                            "tid": tid,
                            "name": "RUN",
                            "is_error": action_result.get("result") != "success",
                            "result": action_result.get("result"),
                            "output": str(final_state.get("observed_text") or "")[:4000],
                            "exit_code": final_state.get("exit_code"),
                        },
                    )
                verdicts.append(action_result)
            try:
                result = self._post_json(
                    "/chat/continue",
                    {
                        "parent_turn_id": turn_id,
                        "action_results": verdicts,
                        "prompt": "continue",
                        "session_id": session_id,
                        "source": self.source,
                    },
                )
            except Exception as e:
                raise _SenseiAbort(f"sensei /chat/continue failed: {e}") from e
            if not isinstance(result, dict):
                raise _SenseiAbort(
                    "sensei /chat/continue returned no JSON", code="bad_continue"
                )
            turn_id = result.get("turn_id") or turn_id
            if result.get("done"):
                # Terminal: render the closing reply, then close. No parking:
                # done means the server closed the turn.
                reply2 = str(result.get("reply") or "")
                if reply2:
                    emit("token", {"text": reply2})
                    self._accumulate_token(stream_id, reply2)
                actions2 = result.get("actions")
                if isinstance(actions2, list):
                    self._emit_action_cards(
                        translator, [a for a in actions2 if isinstance(a, dict)], emit
                    )
                self._finish(
                    session_id, stream_id, translator, result, emit, terminal_note=None
                )
                return
            # Not done: loop processes this continuation result next iteration
            # (emit reply, render cards, park any new approvals, continue).
        # Round cap hit: close honestly instead of looping forever, and say so
        # on screen. Silence here left chats parked on a half-finished step.
        note = (
            f"I used all {MAX_ROUNDS} steps on this message and stopped before "
            'finishing. Say "continue" and I will pick up where I left off.'
        )
        emit("token", {"text": note})
        self._accumulate_token(stream_id, note)
        self._replies.append(note)
        emit(
            "done",
            {
                "session": {"session_id": session_id},
                "stream_id": stream_id,
                "status": "completed",
                "terminal_reason": "round_budget_exceeded",
            },
        )
        emit("stream_end", {"session_id": session_id})

    # -- /agui/run streaming read --------------------------------------------------
    def _read_agui_run(
        self, body: dict, translator: SenseiEventTranslator, stream_id: str, emit
    ) -> dict | None:
        """Stream one /agui/run SSE body. Returns the RUN_FINISHED payload,
        or None when the transport died before RUN_FINISHED/RUN_ERROR."""
        try:
            resp = self._open_agui_run(body)
        except Exception as e:
            raise _SenseiAbort(f"cannot reach sensei at {self.base_url}: {e}") from e
        finished: dict | None = None
        saw_terminal = False
        try:

            def _cancel_check():
                if self._cancelled(stream_id):
                    raise _CancelRequested()

            for event, data_text in iter_sse_frames(resp, cancel_check=_cancel_check):
                payload = _json_or_text(data_text)
                if not isinstance(payload, dict):
                    payload = {"_raw": payload}
                if event == "RUN_STARTED":
                    translator.on_run_started(payload)
                elif event == "TOOL_CALL_START":
                    translator.on_tool_call_start(payload)
                elif event == "TOOL_CALL_ARGS":
                    translator.on_tool_call_args(payload)
                    self._note_live_tool(stream_id, payload)
                elif event == "TOOL_CALL_RESULT":
                    translator.on_tool_call_result(payload)
                elif event == "CUSTOM":
                    translator.on_custom_blocked(payload)
                elif event == "TEXT_MESSAGE_START":
                    pass
                elif event == "TEXT_MESSAGE_CONTENT":
                    before = len(translator.reply_text)
                    translator.on_text_content(payload)
                    self._accumulate_token(stream_id, translator.reply_text[before:])
                elif event == "TEXT_MESSAGE_END":
                    pass
                elif event == "RUN_FINISHED":
                    finished = dict(payload)
                    saw_terminal = True
                    break
                elif event == "RUN_ERROR":
                    translator.on_run_error(payload)
                    saw_terminal = True
                    break
        except _CancelRequested:
            try:
                resp.close()
            except Exception:
                pass
            raise
        finally:
            try:
                resp.close()
            except Exception:
                pass
        if translator.run_error is not None:
            error = translator.run_error
            raise _SenseiAbort(
                str(error.get("message") or "sensei run failed"),
                code=str(error.get("code") or "run_error"),
            )
        if not saw_terminal:
            return None  # dropped mid-stream
        # RUN_FINISHED extras (turn_id/done/reply/actions/...) ride on the
        # finished payload when the server supplies them; streamed state
        # (reply text, collected args, blocked markers) stays authoritative
        # otherwise. final_actions()/final_blocked() encode that precedence.
        assert finished is not None
        translator.on_run_finished(finished)
        if finished.get("terminal_reason"):
            translator.terminal_reason = finished["terminal_reason"]
        if finished.get("reply") and not translator.reply_text:
            translator.reply_text = str(finished["reply"])
        return {**finished, "reply": translator.reply_text}

    def _note_live_tool(self, stream_id: str, payload: dict):
        try:
            from api.config import STREAM_LIVE_TOOL_CALLS, STREAMS_LOCK
        except Exception:
            return
        try:
            args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
            with STREAMS_LOCK:
                STREAM_LIVE_TOOL_CALLS.setdefault(stream_id, []).append(
                    {
                        "name": str(
                            payload.get("toolCallId")
                            and self._tool_name_hint(payload)
                            or "action"
                        ),
                        "target": (
                            args.get("target") if isinstance(args, dict) else ""
                        ),
                    }
                )
        except Exception:
            pass

    @staticmethod
    def _tool_name_hint(payload: dict) -> str:
        args = payload.get("args")
        if isinstance(args, dict) and args.get("kind"):
            return str(args["kind"])
        return "action"

    # -- action cards -----------------------------------------------------------------
    def _emit_action_cards(
        self, translator: SenseiEventTranslator, actions: list[dict], emit
    ) -> None:
        blocked_args_ids = {
            id(translator.args_by_id.get(str(entry.get("toolCallId") or "")))
            for entry in translator.blocked
            if isinstance(entry, dict)
            and isinstance(
                translator.args_by_id.get(str(entry.get("toolCallId") or "")),
                dict,
            )
        }
        for action in actions:
            if not isinstance(action, dict):
                continue
            if id(action) in blocked_args_ids:
                continue  # CUSTOM blocked action is represented by its approval card
            if id(action) in translator._rendered:
                continue  # already painted live from TOOL_CALL_ARGS/RESULT
            kind = str(action.get("kind") or "action")
            target = str(action.get("target") or "")
            tid = str(action.get("id") or uuid.uuid4().hex)
            if server_executed(action):
                status = str(action.get("status") or "")
                preview = str(action.get("observed_text") or target or "")[:500]
                emit(
                    "tool",
                    {
                        "name": kind,
                        "tid": tid,
                        "target": target,
                        "args": action,
                        "preview": preview,
                    },
                )
                emit(
                    "tool_complete",
                    {
                        "tid": tid,
                        "name": kind,
                        "is_error": status not in ("success", "planned"),
                    },
                )
            elif approval_needed(action):
                continue  # raised as an approval card by the caller
            else:
                # Planned / preview actions (incl. BROWSER_* and the
                # DONE/SEND_EMAIL/SEND_TELEGRAM/FBPOST fallback kinds):
                # display only, never execute.
                emit(
                    "tool",
                    {
                        "name": kind,
                        "tid": tid,
                        "target": target,
                        "args": action,
                        "preview": str(target or "")[:500],
                    },
                )
                emit("tool_complete", {"tid": tid, "name": kind, "is_error": False})

    @staticmethod
    def _tool_call_id(translator: SenseiEventTranslator, action: dict) -> str:
        action_id = str(action.get("id") or "")
        for tool_call_id, buffered in translator.args_by_id.items():
            if (
                isinstance(buffered, dict)
                and str(buffered.get("id") or "") == action_id
            ):
                return str(tool_call_id)
        return action_id or uuid.uuid4().hex

    def _blocked_to_actions(self, translator: SenseiEventTranslator) -> list[dict]:
        """Turn CUSTOM{blocked} markers into approval actions.

        Kind/target come from the buffered TOOL_CALL_ARGS for the same
        toolCallId (the real server emits START, ARGS, then CUSTOM per
        blocked action); the reason becomes the card text.
        """
        actions = []
        for entry in translator.blocked:
            if not isinstance(entry, dict):
                continue
            tool_id = str(entry.get("toolCallId") or "")
            buffered = translator.args_by_id.get(tool_id, {})
            if not isinstance(buffered, dict):
                buffered = {}
            merged = dict(buffered)
            merged.setdefault("id", uuid.uuid4().hex)
            merged["status"] = "waiting_for_approval"
            merged["requires_confirm"] = True
            merged["executed"] = False
            merged["blocked"] = True
            reason = str(entry.get("reason") or "")
            if reason and not str(merged.get("target") or ""):
                merged["target"] = reason
            merged["block_reason"] = reason
            actions.append(merged)
        return actions

    # -- approvals ----------------------------------------------------------------------
    def _await_decisions(
        self,
        session_id: str,
        stream_id: str,
        pending: list[dict],
        translator: SenseiEventTranslator,
        emit,
        put,
    ):
        """Submit one approval card per action, wait for every choice.

        Returns [(action, choice)] or None when the stream was cancelled.
        """
        from api.route_approvals import (
            _lock as _approval_lock,
            _pending as _pending_store,
        )
        from api.route_approvals import submit_pending

        waiters = []
        for action in pending:
            approval_id = str(action.get("approval_id") or uuid.uuid4().hex)
            action["approval_id"] = approval_id
            kind = str(action.get("kind") or "action")
            target = str(action.get("target") or "")
            description = (
                f"Sensei proposed {kind}: {target}".strip()[:500]
                or "Sensei proposed an action"
            )
            entry = {
                "approval_id": approval_id,
                "command": target or kind,
                "description": description,
                "pattern_key": f"sensei:{approval_id}",
                "pattern_keys": [f"sensei:{approval_id}"],
                "sensei_action_id": action.get("id"),
                "stream_id": stream_id,
                "source": "sensei-adapter",
            }
            evt = register_approval_waiter(session_id, approval_id)
            submit_pending(session_id, entry)
            with _approval_lock:
                store = _pending_store.get(session_id)
                total = len(store) if isinstance(store, list) else (1 if store else 0)
            emit("approval", {"pending": dict(entry), "pending_count": total})
            waiters.append((action, approval_id, evt))
        decisions = []
        for action, approval_id, evt in waiters:
            while True:
                if self._cancelled(stream_id):
                    return None
                if evt.wait(timeout=APPROVAL_POLL_SECONDS):
                    break
            choice = take_decision(session_id, approval_id)
            decisions.append((action, choice or "deny"))
        return decisions

    # -- finish ----------------------------------------------------------------------------
    def _finish(
        self,
        session_id: str,
        stream_id: str,
        translator: SenseiEventTranslator,
        result: dict,
        emit,
        terminal_note: str | None,
    ) -> None:
        session_payload: dict = {"session_id": session_id}
        try:
            # The page replaces its chat with done.session; the normal agent
            # path sends the full finished chat. Sending only the id made the
            # page empty itself and show the welcome screen after every reply
            # (2026-12-17) until a manual refresh.
            from api.helpers import redact_session_data
            from api.models import get_session
            from api.streaming import _session_payload_with_full_messages

            _reply_text = "\n\n".join(r for r in self._replies if r)
            try:
                _plan_card = plan_card_for_turn(
                    session_id, _reply_text, getattr(translator, "collected", None)
                )
            except Exception:
                logger.exception("sensei adapter: could not build the plan letter")
                _plan_card = None
            persist_sensei_turn(
                session_id,
                _reply_text,
                model=getattr(self, "_answering_model", "")
                or str(translator.model or result.get("model") or ""),
                tool_calls=getattr(self, "_tool_records", None),
                plan_letter=_plan_card,
            )
            _done_session = get_session(session_id)
            session_payload = redact_session_data(
                _session_payload_with_full_messages(
                    _done_session,
                    tool_calls=list(getattr(_done_session, "tool_calls", None) or []),
                )
            )
        except Exception:
            logger.exception("sensei adapter: could not build done session payload")
        done_payload: dict = {
            "session": session_payload,
            "usage": sensei_usage_payload(session_payload),
            "stream_id": stream_id,
            "status": "completed",
            "sensei_route": translator.route or result.get("route"),
            "sensei_model": translator.model or result.get("model"),
            "sensei_latency_ms": (
                translator.latency_ms
                if translator.latency_ms is not None
                else result.get("latency_ms")
            ),
            "sensei_turn_id": translator.turn_id or result.get("turn_id"),
            "sensei_done": result.get("done", translator.done),
            "terminal_reason": (
                terminal_note
                or translator.terminal_reason
                or result.get("terminal_reason")
            ),
        }
        emit("done", done_payload)
        emit("stream_end", {"session_id": session_id})


class _SenseiAbort(Exception):
    def __init__(self, message: str, code: str = "sensei_error"):
        super().__init__(message)
        self.code = code


class _StreamGone(Exception):
    pass


class _CancelRequested(Exception):
    pass


def _recording_put(put, records: list):
    """Pass every event on, and keep a saved-chat summary of each tool card.

    Sensei's tool steps reached the page live, but only the reply text was
    saved, so the cards vanished when the turn settled and never came back
    after a reload (2026-12-19). Records use the same shape the bundled
    agent saves in session.tool_calls: name, tid, args, snippet.
    """
    from api.streaming import _tool_result_snippet, _truncate_tool_args

    by_tid: dict = {}

    def recording(event, data):
        try:
            if event == "tool" and isinstance(data, dict):
                tid = str(data.get("tid") or "")
                if tid and tid not in by_tid:
                    rec = {
                        "name": str(data.get("name") or "action"),
                        "tid": tid,
                        "args": _truncate_tool_args(
                            data.get("args") if isinstance(data.get("args"), dict) else {}
                        ),
                        "snippet": _tool_result_snippet(str(data.get("preview") or "")),
                    }
                    by_tid[tid] = rec
                    records.append(rec)
            elif event == "tool_complete" and isinstance(data, dict):
                rec = by_tid.get(str(data.get("tid") or ""))
                if rec is not None:
                    result = data.get("result")
                    if result not in (None, ""):
                        text = result if isinstance(result, str) else json.dumps(result, default=str)
                        rec["snippet"] = _tool_result_snippet(text)
                    if data.get("is_error"):
                        rec["is_error"] = True
        except Exception:
            logger.debug("sensei adapter: tool record failed", exc_info=True)
        return put(event, data)

    return recording


def plan_card_for_turn(session_id: str, reply: str, actions) -> dict | None:
    """The plain-words plan letter for a Plan-mode turn (None when nothing was
    only planned). The request is the user's own message for this turn."""
    from api import plan_letter

    request = ""
    try:
        from api.models import get_session

        s = get_session(session_id)
        request = str(getattr(s, "pending_user_message", "") or "")
        if not request:
            for m in reversed(getattr(s, "messages", None) or []):
                if isinstance(m, dict) and m.get("role") == "user":
                    request = str(m.get("content") or "")
                    break
    except Exception:
        request = ""
    return plan_letter.build_card(reply, actions, request)


def persist_sensei_turn(
    session_id: str, reply: str, model: str = "", tool_calls=None, plan_letter=None
) -> bool:
    """Save Sensei's reply into the chat and clear the running state.

    Without this the reply streamed to the screen but was never stored, so
    the app reloaded the chat, saw no answer and wrote "Response interrupted"
    (2026-12-17). Mirrors what the normal agent path does at turn end.
    """
    import time as _time

    from api.models import get_session
    from api.streaming import _materialize_pending_user_turn_before_error

    s = get_session(session_id)
    if (
        reply
        and s.messages
        and s.messages[-1].get("role") == "assistant"
        and s.messages[-1].get("content") == reply
        and not s.pending_user_message
    ):
        return True  # already saved by an earlier call for this turn
    _materialize_pending_user_turn_before_error(s)
    s.active_stream_id = None
    s.pending_user_message = None
    s.pending_attachments = []
    s.pending_started_at = None
    s.pending_user_source = None
    if reply:
        message = {"role": "assistant", "content": reply, "timestamp": int(_time.time())}
        if model:
            message["model"] = model  # the model that really answered, not the pick
        if plan_letter:
            message["plan_letter"] = plan_letter  # drawn as the Go ahead / Edit / Stop card
        s.messages.append(message)
    if tool_calls:
        idx = len(s.messages) - 1
        known = {tc.get("tid") for tc in (s.tool_calls or []) if isinstance(tc, dict)}
        fresh = [dict(tc, assistant_msg_idx=idx) for tc in tool_calls if tc.get("tid") not in known]
        s.tool_calls = list(s.tool_calls or []) + fresh
    s.save()
    return True


def sensei_usage_payload(session_payload=None, fetch=None) -> dict:
    """Context-meter numbers for the app's context ring (empty if unknown).

    context_length is the active model's real window from Sensei's /status.
    last_prompt_tokens is Sensei's real measurement when it has one for the
    active model; otherwise a chars/4 estimate of the conversation so far,
    which is the same rule of thumb Sensei's own CLI bar falls back to.
    """
    fetch = fetch or _sensei_get_json
    try:
        status = fetch("/status")
        window = int(status.get("ctx_window") or 0)
    except Exception:
        return {}
    if window <= 0:
        return {}
    tokens = 0
    try:
        tokens = int(status.get("ctx_tokens") or 0)
    except (TypeError, ValueError):
        tokens = 0
    if tokens <= 0:
        chars = 0
        for msg in (session_payload or {}).get("messages") or []:
            content = msg.get("content") if isinstance(msg, dict) else ""
            chars += len(content) if isinstance(content, str) else len(str(content))
        tokens = chars // 4
    return {"context_length": window, "last_prompt_tokens": tokens}


def sensei_skills_payload(fetch=None) -> dict:
    """Skills panel data from Sensei's own skill folder (GET /skills).

    The bundled Hermes skills loader needs the Hermes agent package, which this
    app does not ship, so the panel showed "Internal server error".
    """
    fetch = fetch or _sensei_get_json
    try:
        raw = fetch("/skills").get("skills", [])
    except Exception:
        raw = []
    skills = []
    for sk in raw:
        name = str(sk.get("name") or "").strip()
        if not name:
            continue
        skills.append(
            {
                "name": name,
                "description": str(sk.get("description") or ""),
                "category": "Sensei skills",
                "enabled": True,
                "version": str(sk.get("version") or ""),
            }
        )
    return {"skills": sorted(skills, key=lambda x: x["name"])}


# ── Model picker: serve Sensei's own models ───────────────────────────────
# The app's picker used to list the bundled Hermes agent's models. Chat goes
# to Sensei, so the picker lists Sensei's (NVIDIA, OpenRouter, Ollama,
# OpenCode, Meta) and a pick is applied through Sensei's POST /models. No keys
# ever reach the browser.
_PICKER_PROVIDERS = (
    ("meta", "Meta Muse"),
    ("nvidia", "NVIDIA NIM"),
    ("openrouter", "OpenRouter (free)"),
    ("opencode", "OpenCode"),
    ("local", "Local (Ollama)"),
    ("venice", "Venice"),
)
_EMBEDDING_HINTS = ("embed", "bert", "rerank", "minilm", "bge-", "e5-", "gte-")


def _sensei_get_json(path: str, timeout_s: float = 8.0) -> dict:
    req = urllib.request.Request(_sensei_base_url() + path)
    token = _sensei_token()
    if token:
        req.add_header("X-Master-AI-Token", token)
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def sensei_model_groups(fetch=_sensei_get_json) -> dict:
    """Return a /api/models payload built from Sensei's provider lists."""
    groups = []
    active = ""
    try:
        active = str(fetch("/models").get("active") or "")
    except Exception:
        pass
    for key, label in _PICKER_PROVIDERS:
        try:
            models = fetch(f"/models?provider={key}").get("models", [])
        except Exception:
            continue
        out = []
        for m in models:
            pin = str(m.get("pin") or "").strip()
            name = str(m.get("name") or pin)
            if not pin or any(h in name.lower() for h in _EMBEDDING_HINTS):
                continue
            if key == "openrouter" and "free" not in (pin + str(m.get("hint", ""))).lower() and "\U0001f193" not in str(m.get("hint", "")):
                continue  # OpenRouter keys are free-only; hide paid slugs
            out.append({"id": pin, "label": name})
        if out:
            groups.append({"provider": label, "provider_id": key, "models": out})
    default = active or (groups[0]["models"][0]["id"] if groups else "")
    return {
        "active_provider": active.split("::")[0] if "::" in active else "",
        "default_model": default,
        "configured_model_badges": {},
        "groups": groups,
        "aliases": {},
    }


def apply_sensei_model_pick(model) -> None:
    """Tell Sensei which model the user picked (best effort, never raises)."""
    pin = str(model or "").strip()
    if not pin:
        return
    # Only a model Sensei itself offered may repin it. The app's stale
    # default (e.g. openai/gpt-5.4-mini, from the bundled Hermes list) must
    # never override the operator's chosen Sensei model.
    try:
        offered = {
            m["id"]
            for g in sensei_model_groups(fetch=_sensei_get_json)["groups"]
            for m in g["models"]
        }
        if pin not in offered:
            return
        if str(_sensei_get_json("/models").get("active") or "") == pin:
            return
        SenseiChatAdapter()._post_json("/models", {"model": pin}, timeout_s=8.0)
    except Exception:
        pass


def relay_sensei_events(handler, opener=None, max_seconds=3600) -> bool:
    """Relay Sensei's /events stream to the browser from the app's own origin.

    The page's security policy only allows connections to itself, so the voice
    chip reads this route instead of Sensei's port directly. Read-only: nothing
    from the browser is forwarded. Ends when either side disconnects.
    """
    import time as _time

    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(_sensei_base_url() + "/events")
    token = _sensei_token()
    if token:
        req.add_header("X-Master-AI-Token", token)
    try:
        upstream = opener(req, timeout=30)
    except Exception:
        handler.send_response(503)
        handler.send_header("Content-Type", "text/plain")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("Connection", "close")
    handler.end_headers()
    deadline = _time.time() + max_seconds
    try:
        while _time.time() < deadline:
            line = upstream.readline()
            if not line:
                break
            handler.wfile.write(line)
            if line in (b"\n", b"\r\n"):
                handler.wfile.flush()
    except Exception:
        pass
    finally:
        try:
            upstream.close()
        except Exception:
            pass
    handler.close_connection = True
    return True


_PROTOCOL_DONE_RE = _re.compile(r"(?im)^[ \t]*DONE:.*(?:\n|$)")
_DIRECTIVE_LINE_RE = _re.compile(
    r"(?m)^[ \t]*(?:RUN|RUNTERM|READ|CREATE|EDIT|REMEMBER|SEARCH|THINK|RUN_SKILL|SUBAGENT"
    r"|FETCH|MCP_CALL|SEND_EMAIL|SEND_TELEGRAM|FBPOST|BROWSER_[A-Z_]+):.*(?:\n|$)"
)
_PROTOCOL_ASK_RE = _re.compile(r"(?m)^([ \t]*)ASK:[ \t]*")


def clean_sensei_reply_chunk(text):
    """Same cleaning for one streamed chunk, without trimming its edges."""
    if not isinstance(text, str) or not text:
        return text
    out = _PROTOCOL_DONE_RE.sub("", redact_secrets(text))
    return _PROTOCOL_ASK_RE.sub(r"\1", out)


def clean_sensei_reply(text):
    """Hide Sensei's internal wording from the person reading the chat.

    Removes "DONE: ..." status lines, turns "ASK: question" into just the
    question, and cuts a raw Python traceback tail ("(raw: ... File ...") that
    some skill errors append. Never raises; non-text passes through.
    """
    if not isinstance(text, str) or not text:
        return text
    out = _PROTOCOL_DONE_RE.sub("", redact_secrets(text))
    out = _DIRECTIVE_LINE_RE.sub("", out)  # the action cards already show these
    out = _PROTOCOL_ASK_RE.sub(r"\1", out)
    cut = out.find("(raw:")
    if cut != -1 and ("Traceback" in out[cut:] or 'File "' in out[cut:]):
        out = out[:cut]
    return _re.sub(r"\n{3,}", "\n\n", out).strip()


_MODE_PREFIX = {
    "plan": "[PLAN MODE: do not run commands or change anything. Reply with a short numbered plan and wait for the go-ahead.]\n\n",
    "review": "[REVIEW MODE: before any step that changes a file or runs a command, say what you will do and wait for a yes.]\n\n",
}


_APP_NOTE = (
    "[WEB APP: this chat runs inside the Master AI web app, which cannot open or "
    "control a browser, so never emit BROWSER_* lines here; answer directly or read "
    "files instead. The app's own code is in ~/master-ai-webui-test (the home-screen "
    "cards are the buttons in static/index.html).]\n\n"
)


def with_app_note(msg_text):
    """Tell Sensei where it is running so it stops planning browser steps that
    the web app can never perform. Never raises; non-text passes through."""
    return _APP_NOTE + msg_text if isinstance(msg_text, str) and msg_text else msg_text


# The Common AI "digital relative" voice (B2, 2026-12-20). OFF unless the flag
# file exists, so the owner's own Sensei chats are never changed. The text is the
# approved soul, kept in its own profile folder (not the owner's default one).
RELATIVE_SOUL_FLAG = ".master_ai_relative_soul_on"
RELATIVE_SOUL_FILE = (".master_ai_profiles", "relative", "soul.md")
RELATIVE_SOUL_MAX_CHARS = 6000  # room for the voice plus the safety rules


# This chat is a conversation with a person, not a task on the host computer. A
# customer's chat must never search the host's folders or show raw commands.
RELATIVE_CONVERSATION_RULE = (
    "This chat is a conversation with a person, not a computer task. Answer from "
    "what they tell you or paste. Never search this computer's folders, open files "
    "or run commands unless they give an exact file path and ask you to open it. "
    "If you need something (a letter, a number, a date), ask them to type or paste it."
)


def _home_dir():
    import pwd
    from pathlib import Path

    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, OSError):
        return Path.home()


def relative_soul_text() -> str:
    """The relative's soul, or "" when the voice is off, the file is missing or
    empty. A "]" inside it becomes ")" so the one bracketed block stays one
    block for the sidebar. Never raises."""
    try:
        home = _home_dir()
        if not (home / RELATIVE_SOUL_FLAG).exists():
            return ""
        text = home.joinpath(*RELATIVE_SOUL_FILE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.strip()[:RELATIVE_SOUL_MAX_CHARS].replace("]", ")")


def with_relative_soul(msg_text):
    """Put the relative's voice in front of the message when it is switched on.
    Never raises; off, or non-text, passes the message through unchanged."""
    soul = relative_soul_text()
    if not soul or not isinstance(msg_text, str) or not msg_text:
        return msg_text
    name = ""
    try:
        from api.first_run import person_name

        name = person_name()
    except Exception:
        name = ""
    about = (
        f"\nThe person's name is {name}. Use it warmly now and then, not in every reply."
        if name
        else ""
    )
    return (
        "[COMMON AI VOICE: who you are and how you speak in this chat. "
        "Follow it in every reply.\n" + soul + about + "\n" + RELATIVE_CONVERSATION_RULE
        + "]\n\n" + msg_text
    )


def with_mode_prefix(msg_text, mode=None):
    """Tell Sensei which mode the app is in. Auto adds nothing; never raises."""
    try:
        if mode is None:
            from api.mode_state import get_mode

            mode = get_mode()
    except Exception:
        return msg_text
    prefix = _MODE_PREFIX.get(mode, "")
    return prefix + msg_text if prefix and isinstance(msg_text, str) else msg_text


def run_sensei_streaming(
    session_id,
    msg_text,
    model,
    workspace,
    stream_id,
    attachments=None,
    *,
    model_provider=None,
    goal_related=False,
    moa_config=None,
) -> None:
    """Worker-thread entry with the same shape _start_run uses.

    Called instead of _run_agent_streaming when MASTER_AI_CHAT_BACKEND=sensei.
    """
    adapter = SenseiChatAdapter()
    apply_sensei_model_pick(model)
    adapter.start_run(
        session_id=session_id,
        msg=with_relative_soul(with_app_note(with_mode_prefix(msg_text))),
        model=model,
        model_provider=model_provider,
        workspace=workspace,
        stream_id=stream_id,
        attachments=attachments,
    )
