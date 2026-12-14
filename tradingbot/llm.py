"""One way for TIIM's agents to ask Claude a question and get JSON back.

Backends, in order of preference:
  * ApiLLM        - ANTHROPIC_API_KEY (pay per use), structured JSON output
  * ClaudeCodeLLM - your Claude Pro/Max subscription through Claude Code (`claude -p`), using
                    CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`
  * None          - no Claude: agents that need it simply step aside and TIIM decides alone

Every call goes through a Budget (Claude Pro has usage limits) and, for Claude Code, a process lock
so a small server never runs two `claude` processes at once.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass

import pandas as pd

log = logging.getLogger(__name__)

# Only one `claude` process at a time per slot on the whole machine: the news reader, the desk (threads in the
# agent) and the nightly Strategy Lab (its own process) share the main slot. The Learning Center has its own slot
# (CAMPUS_OWN_SLOT, default on) so a long study session never makes the desk wait - two processes at most.
class _CliLock:
    def __init__(self, name: str = "claude-cli") -> None:
        self.name = name
        self._thread_lock = threading.Lock()

    def __enter__(self):
        self._thread_lock.acquire()
        self._fh = None
        try:
            import fcntl

            from .config import DATA_DIR

            DATA_DIR.mkdir(parents=True, exist_ok=True)
            self._fh = open(DATA_DIR / f".{self.name}.lock", "w")
            fcntl.flock(self._fh, fcntl.LOCK_EX)
        except (ImportError, OSError):  # pragma: no cover - non-POSIX
            pass
        return self

    def __exit__(self, *exc):
        if self._fh is not None:
            self._fh.close()   # releases the flock
        self._thread_lock.release()
        return False


CLI_LOCK = _CliLock()
STUDY_LOCK = _CliLock("claude-cli-study")

# Built-in Claude Code tools the study sessions may never use (they only read the web).
_NO_LOCAL_TOOLS = ["Bash", "Edit", "MultiEdit", "Write", "NotebookEdit", "Read", "Glob", "Grep", "Task", "TodoWrite"]

API_MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}


def extract_json(text: str) -> dict | None:
    try:
        return json.loads(text[text.index("{"): text.rindex("}") + 1])
    except (ValueError, TypeError):
        return None


def _last_json(text: str) -> dict | None:
    """The last complete JSON object in `text` (research replies may have notes before it)."""
    end = text.rfind("}")
    while end != -1:
        start = text.rfind("{", 0, end)
        while start != -1:
            try:
                v = json.loads(text[start:end + 1])
                if isinstance(v, dict):
                    return v
            except ValueError:
                pass
            start = text.rfind("{", 0, start)
        end = text.rfind("}", 0, end)
    return None


class Budget:
    """Daily call allowance, kept in the journal so restarts don't reset it."""

    def __init__(self, journal, limit: int, key: str = "desk") -> None:
        self.j, self.limit, self.key = journal, limit, key
        self._lock = threading.Lock()

    def _state(self) -> dict:
        today = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")
        st = self.j.get(f"llm_budget:{self.key}") or {}
        return st if st.get("date") == today else {"date": today, "used": 0}

    @property
    def used(self) -> int:
        return int(self._state()["used"])

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    def take(self) -> bool:
        with self._lock:
            st = self._state()
            if st["used"] >= self.limit:
                return False
            st["used"] += 1
            self.j.set(f"llm_budget:{self.key}", st)
            return True


@dataclass
class Reply:
    data: dict | None
    error: str = ""


class ApiLLM:
    name = "claude-api"

    def __init__(self) -> None:
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic()

    def ask(self, system: str, prompt: str, schema: dict, model: str, timeout: int = 180) -> Reply:
        a = self.anthropic
        try:
            r = self.client.beta.messages.create(
                model=API_MODELS.get(model, model), max_tokens=8000, system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", timeout=timeout,
            )
        except a.RateLimitError:
            return Reply(None, "rate limited")
        except a.APIStatusError as e:
            return Reply(None, f"API error {e.status_code}")
        except a.APIConnectionError:
            return Reply(None, "Claude unreachable")
        if r.stop_reason in ("refusal", "max_tokens"):
            return Reply(None, f"stopped: {r.stop_reason}")
        text = next((b.text for b in r.content if b.type == "text"), "")
        data = extract_json(text)
        return Reply(data, "" if data is not None else "reply was not JSON")


    def research(self, system: str, prompt: str, model: str, domains: list[str], searches: int = 3,
                 fetches: int = 3, timeout: int = 420, lock=None) -> Reply:
        """Like ask, but Claude may search the web and read pages - only on `domains`, at most `searches`
        searches and `fetches` pages. The reply ends with one JSON object (see the prompt)."""
        a = self.anthropic
        tools = []
        if searches > 0:
            tools.append({"type": "web_search_20260318", "name": "web_search", "max_uses": searches,
                          "allowed_domains": domains})
        if fetches > 0:
            tools.append({"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": fetches,
                          "allowed_domains": domains})
        messages = [{"role": "user", "content": prompt}]
        try:
            for _ in range(4):                       # server tools can pause a long turn; resume it
                r = self.client.beta.messages.create(
                    model=API_MODELS.get(model, model), max_tokens=16000, system=system, messages=messages,
                    tools=tools, output_config={"effort": "medium"},
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", timeout=timeout,
                )
                if r.stop_reason != "pause_turn":
                    break
                messages.append({"role": "assistant", "content": r.content})
        except a.RateLimitError:
            return Reply(None, "rate limited")
        except a.APIStatusError as e:
            return Reply(None, f"API error {e.status_code}")
        except a.APIConnectionError:
            return Reply(None, "Claude unreachable")
        if r.stop_reason in ("refusal", "max_tokens"):
            return Reply(None, f"stopped: {r.stop_reason}")
        text = "".join(b.text for b in r.content if b.type == "text")
        data = _last_json(text)
        return Reply(data, "" if data is not None else "reply was not JSON")


class ClaudeCodeLLM:
    name = "claude-subscription"

    def __init__(self, binary: str) -> None:
        self.binary = binary

    def ask(self, system: str, prompt: str, schema: dict, model: str, timeout: int = 240) -> Reply:
        full = (system + "\n\n" + prompt + "\n\nDo not use any tools. Reply with ONLY one JSON object, no other text, "
                "matching this JSON schema:\n" + json.dumps(schema))
        cmd = [self.binary, "-p", full, "--output-format", "json", "--max-turns", "1"]
        if model:
            cmd += ["--model", model]
        return self._run(cmd, timeout, CLI_LOCK)

    def research(self, system: str, prompt: str, model: str, domains: list[str], searches: int = 3,
                 fetches: int = 3, timeout: int = 420, lock=None) -> Reply:
        """Claude Code with web search and page reading only, pages limited to `domains`. No local tools."""
        full = (system + "\n\n" + prompt + f"\n\nYou may use WebSearch at most {searches} times and WebFetch at most "
                f"{fetches} times, and only read pages on these sites: {', '.join(domains)}. "
                "Finish with ONLY one JSON object as your final message, no other text.")
        allowed = (["WebSearch"] if searches > 0 else []) + ([f"WebFetch(domain:{d})" for d in domains] if fetches > 0 else [])
        cmd = [self.binary, "-p", full, "--output-format", "json", "--max-turns", str(searches + fetches + 2),
               "--allowedTools", *allowed, "--disallowedTools", *_NO_LOCAL_TOOLS]
        if model:
            cmd += ["--model", model]
        return self._run(cmd, timeout, lock or CLI_LOCK, last=True)

    def _run(self, cmd: list[str], timeout: int, lock, last: bool = False) -> Reply:
        try:
            with lock, tempfile.TemporaryDirectory() as empty:
                env = dict(os.environ, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=empty, env=env)
            envelope = json.loads(proc.stdout or "{}")
            if proc.returncode != 0 or envelope.get("is_error"):
                return Reply(None, str(envelope.get("result") or proc.stderr or "claude failed")[:200])
            text = str(envelope.get("result", ""))
            data = _last_json(text) if last else extract_json(text)
            return Reply(data, "" if data is not None else "reply was not JSON")
        except subprocess.TimeoutExpired:
            return Reply(None, "Claude took too long")
        except Exception as e:  # pragma: no cover - environment specific
            return Reply(None, str(e)[:200])


def make_llm():
    """Claude API key first, then the Claude subscription via Claude Code, else None."""
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            return ApiLLM()
        except ImportError:
            log.warning("anthropic package not installed")
    if os.getenv("CLAUDE_CODE_OAUTH_TOKEN"):
        from .news.classify import find_claude_cli

        cli = find_claude_cli()
        if cli:
            return ClaudeCodeLLM(cli)
        log.warning("CLAUDE_CODE_OAUTH_TOKEN is set but the `claude` command isn't installed - desk agents are off")
    return None
