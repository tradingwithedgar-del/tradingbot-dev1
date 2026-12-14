import json

import pandas as pd
from fastapi.testclient import TestClient

from tradingbot.campus import (AGENT_IDS, Campus, allowed_source, desk_memo, lounge_breaks, memo_text, persona,
                               session_windows)
from tradingbot.config import Settings
from tradingbot.journal import Journal
from tradingbot.lab import LAB_CONDITIONS
from tradingbot.llm import Reply

MON = pd.Timestamp("2026-12-14T00:00:00+00:00")       # a Monday


class FakeLLM:
    """Stands in for Claude: answers by schema, records every call."""
    name = "fake"

    def __init__(self):
        self.asks, self.researched = [], []

    def research(self, system, prompt, model, domains, searches=3, fetches=3, timeout=0, lock=None):
        self.researched.append((system, prompt, domains, lock))
        n = len(self.researched)
        return Reply({"topic": f"topic {n}", "summary": "what I learned", "takeaways": ["a", "b"],
                      "apply": "wait for the retest before entering",
                      "sources": [{"title": "ok", "url": "https://www.investopedia.com/x"},
                                  {"title": "not allowed", "url": "https://random-blog.example.com/y"}]})

    def ask(self, system, prompt, schema, model, timeout=0):
        self.asks.append((system, prompt, model))
        props = schema["properties"]
        if "memo" in props:
            return Reply({"memo": "Trade fewer, cleaner retests.", "watch": ["spread at the open"]})
        if "ideas" in props:
            return Reply({"ideas": [{"conditions": [{"name": LAB_CONDITIONS[0], "params": []},
                                                    {"name": LAB_CONDITIONS[1], "params": []}],
                                     "stop_atr": 1.5, "target_r": 1.0, "max_bars": 12, "why": "from topic 1"}]})
        if "activity" in props:
            return Reply({"activity": "playing chess on the sofa", "thought": "patience wins", "new_interest": "go",
                          "mood": "calm"})
        return Reply(None, "unknown schema")


def _campus(tmp_path, llm=None, daily=100):
    s = Settings()
    s.mode = "demo"
    s.campus.daily_calls = daily
    j = Journal(tmp_path / "c.db", mode="demo")
    c = Campus(s, j, llm or FakeLLM(), background=False)
    return c, j


def test_four_sessions_each_have_a_briefing_and_a_last_hour_study():
    w = session_windows(MON, MON + pd.Timedelta(days=1))
    kinds = {(x["session"], x["kind"]) for x in w}
    for name in ("Sydney", "Tokyo", "London", "New York"):
        assert (name, "study") in kinds
    study = {x["session"]: x for x in w if x["kind"] == "study"}
    assert study["London"]["start"].hour == 16 and study["London"]["end"].hour == 17          # GMT in December
    assert study["New York"]["start"].hour == 21                                              # 16:00 New York
    assert all((x["end"] - x["start"]) == pd.Timedelta(hours=1) for x in study.values())
    summer = session_windows(pd.Timestamp("2026-07-14", tz="UTC"), pd.Timestamp("2026-07-15", tz="UTC"))
    assert {x["start"].hour for x in summer if x["session"] == "London" and x["kind"] == "study"} == {15}   # BST
    sat = pd.Timestamp("2026-12-19", tz="UTC")
    assert not [x for x in session_windows(sat, sat + pd.Timedelta(days=1)) if x["date"] == "2026-12-19"]


def test_lounge_breaks_avoid_study_hours_and_are_stable():
    b = lounge_breaks("2026-12-14")
    assert {x["agent"] for x in b} == set(AGENT_IDS) and b == lounge_breaks("2026-12-14")
    study = [w for w in session_windows(MON, MON + pd.Timedelta(days=1)) if w["kind"] == "study"]
    for x in b:
        assert not any(w["start"] < x["end"] and w["end"] > x["start"] for w in study)


def test_only_approved_sites_count_as_sources():
    d = ["investopedia.com", "federalreserve.gov"]
    assert allowed_source("https://www.investopedia.com/terms/x.asp", d)
    assert allowed_source("https://federalreserve.gov/a", d)
    assert not allowed_source("https://investopedia.com.evil.io/", d)
    assert not allowed_source("javascript:alert(1)", d) and not allowed_source("", d)


def test_study_hour_writes_notes_then_the_briefing_feeds_desk_and_lab(tmp_path):
    llm = FakeLLM()
    c, j = _campus(tmp_path, llm)
    study = next(w for w in session_windows(MON, MON + pd.Timedelta(days=1)) if w["session"] == "London" and w["kind"] == "study")
    c.now = lambda: study["start"] + pd.Timedelta(minutes=5)
    assert c.tick() and not c.tick()                       # once per window
    notes = c.notes()
    assert [n["agent"] for n in notes] == AGENT_IDS
    assert all(len(n["sources"]) == 1 and "investopedia" in n["sources"][0]["url"] for n in notes)   # off-list source dropped
    assert all(d == c.cfg.domains for _, _, d, _ in llm.researched)
    assert "situation" in llm.researched[0][1]
    # the next session's open: the desk is briefed, a memo is written and rules are queued for the Lab
    ny = next(w for w in session_windows(MON, MON + pd.Timedelta(days=1)) if w["session"] == "New York" and w["kind"] == "briefing")
    c.now = lambda: ny["start"] + pd.Timedelta(minutes=2)
    assert c.tick()
    memo = j.get("campus:memo")
    assert memo["text"] == "Trade fewer, cleaner retests." and memo["session"] == "New York"
    assert all(n["briefed"] for n in c.notes())
    q = j.get("campus:lab_queue")
    assert len(q) == 1 and json.loads(q[0]["genome"])
    kinds = [e["kind"] for e in j.events(500)]
    assert kinds.count("study") >= 10 and kinds.count("teach") >= 12
    # the desk reads the memo (fresh), and stops reading it once it's stale
    assert desk_memo(j, c.s, ny["start"] + pd.Timedelta(hours=1))["text"] == memo["text"]
    assert "never overrides" in memo_text(memo)
    assert desk_memo(j, c.s, ny["start"] + pd.Timedelta(days=3)) is None


def test_daily_budget_caps_the_learning_center(tmp_path):
    c, j = _campus(tmp_path, daily=3)
    study = next(w for w in session_windows(MON, MON + pd.Timedelta(days=1)) if w["kind"] == "study")
    c.now = lambda: study["start"] + pd.Timedelta(minutes=1)
    c.tick()
    assert len(c.notes()) == 3
    assert any("budget is used up" in e["message"] for e in j.events(100))


def test_lounge_break_grows_the_persona(tmp_path):
    c, j = _campus(tmp_path)
    b = next(x for x in lounge_breaks("2026-12-14") if x["agent"] == "bear")
    before = persona(j, "bear")
    c.lounge(b)
    p = persona(j, "bear")
    assert "go" in p["interests"] and p["mood"] == "calm" and p["memories"] and p["traits"] == before["traits"]
    e = [e for e in j.events(10) if e["kind"] == "lounge"][0]
    assert e["data"]["agent"] == "bear" and "chess" in e["data"]["activity"]


def test_campus_is_off_without_claude_or_when_disabled(tmp_path):
    c, _ = _campus(tmp_path)
    c.llm = None
    assert not c.tick(MON + pd.Timedelta(hours=16, minutes=5))
    c2, _ = _campus(tmp_path / "x")
    c2.cfg.enabled = False
    assert not c2.tick(MON + pd.Timedelta(hours=16, minutes=5))


def test_office_shows_the_campus_and_the_screens(tmp_path):
    from tradingbot.dashboard.app import create_app
    from tradingbot.office import office_day

    c, j = _campus(tmp_path)
    study = next(w for w in session_windows(MON, MON + pd.Timedelta(days=1)) if w["session"] == "London" and w["kind"] == "study")
    c.now = lambda: study["start"] + pd.Timedelta(minutes=5)
    c.tick()
    c.lounge(lounge_breaks("2026-12-14")[0])
    view = {"symbol": "US500", "updated": "2026-12-14T16:00:00+00:00", "t": ["2026-12-14T15:45:00+00:00", "2026-12-14T16:00:00+00:00"],
            "open": [1, 2], "high": [2, 3], "low": [0.5, 1.5], "close": [2, 2.5], "ema50": [1, 1.1], "ema200": [1, 1],
            "rsi": [50, 55], "macd_hist": [0, 0.1], "zones": [], "swings": [], "divergences": [], "read": {"bias": "bull"}}
    for sym in ("US500", "XAUUSD", "USTECH", "EURUSD"):
        j.set(f"view:demo:{sym}", dict(view, symbol=sym))
    d = office_day(j, "demo", "2026-12-14")
    assert d["campus"]["windows"] and len(d["campus"]["lounge"]) == 10 and set(d["campus"]["personas"]) == set(AGENT_IDS)
    study_tasks = [t for t in d["tasks"] if t.get("kind") == "study" and t.get("phase") == "note"]
    assert {t["agent"] for t in study_tasks} == set(AGENT_IDS)
    assert {th["kind"] for th in d["threads"]} >= {"class", "lounge"}
    assert d["screens"]["now"] and len(d["screens"]["majors"]) == 3
    assert d["screens"]["now"]["symbol"] not in {m["symbol"] for m in d["screens"]["majors"]}
    r = TestClient(create_app(tmp_path / "c.db")).get("/api/screens", params={"mode": "demo"})
    assert r.status_code == 200
    body = r.json()
    assert body["now"]["view"]["close"] and len(body["majors"]) == 3 and "trades" in body["now"]


def test_desk_debates_read_the_memo_and_record_it(tmp_path):
    from tradingbot.backtest import run_backtest, synthetic
    from tradingbot.desk import Desk
    class Capture:
        name = "fake"

        def __init__(self):
            self.prompts = []

        def ask(self, system, prompt, schema, model, timeout=0):
            self.prompts.append(system + prompt)
            props = schema["properties"]
            if "action" in props:
                return Reply({"action": "take", "confidence": 70, "reason": "ok"})
            if "rebuttal" in props:
                return Reply({"rebuttal": "no", "conviction": 4})
            if "case" in props:
                return Reply({"case": "because", "conviction": 6, "key_risk": "x"})
            if "markets" in props:
                return Reply({"markets": [{"symbol": "A", "bias": "bull", "confidence": 60, "drivers": "d", "risks": "r"}],
                              "overview": "calm"})
            return Reply(None, "unknown schema")

    llm = Capture()

    def make(settings, journal):
        journal.set("campus:memo", {"at": pd.Timestamp.now(tz="UTC").isoformat(), "session": "London",
                                    "text": "Skip retests into the 4H supply zone.", "watch": ["4H zones"]})
        return Desk(settings, journal, llm, background=False)

    j = run_backtest({"A": synthetic(1200, 1.10, seed=3)}, Settings(), db_path=tmp_path / "m.db", seed=2, desk_factory=make)
    assert any("Skip retests into the 4H supply zone." in p for p in llm.prompts)
    assert any("Your personality" in p for p in llm.prompts)
    debated = [t for t in j.trades("mode='backtest'") if (t.get("decision") or {}).get("desk")]
    assert debated and all(t["decision"]["desk"].get("memo_at") for t in debated)


def test_study_through_the_subscription_can_only_read_the_web(monkeypatch):
    import subprocess

    from tradingbot import llm as L

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
        out = json.dumps({"result": 'Reading done. {"draft": 1} Final: {"topic": "t", "summary": "s", "takeaways": [], '
                                    '"apply": "a", "sources": []}'})
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(L.subprocess, "run", fake_run)
    r = L.ClaudeCodeLLM("claude").research("sys", "go", "sonnet", ["investopedia.com", "bis.org"], 2, 3, lock=L.STUDY_LOCK)
    assert r.data["topic"] == "t"                                             # the last JSON object wins
    cmd = seen["cmd"]
    allowed = cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")]
    assert allowed == ["WebSearch", "WebFetch(domain:investopedia.com)", "WebFetch(domain:bis.org)"]
    denied = cmd[cmd.index("--disallowedTools") + 1:cmd.index("--model")]
    assert {"Bash", "Write", "Edit", "Read"} <= set(denied)
    assert cmd[cmd.index("--max-turns") + 1] == "7"


def test_learning_center_rules_are_backtested_first_by_the_lab():
    from tradingbot.backtest import synthetic
    from tradingbot.config import LabConfig
    from tradingbot.lab import clean_idea, run_lab

    cfg = LabConfig()
    cfg.candidates_per_night, cfg.min_trades, cfg.min_win_rate, cfg.require_profit = 4, 20, 0.3, False
    g = clean_idea({"conditions": [{"name": LAB_CONDITIONS[0], "params": []}, {"name": LAB_CONDITIONS[1], "params": []}],
                    "stop_atr": 1.5, "target_r": 1.0, "max_bars": 12, "why": "x"})
    rep = run_lab({"US30": synthetic(2000, 100, seed=1)}, cfg, {}, seed=1, queued=[{"genome": g.to_json()}, {"genome": "junk"}])
    assert [r["gid"] for r in rep["learning_center"]] == [g.gid]


def test_big_screens_show_one_index_one_commodity_one_crypto(tmp_path):
    from tradingbot.journal import Journal
    from tradingbot.office import screens

    j = Journal(tmp_path / "s.db", mode="demo")
    for sym in ("ORCL", "TMUS", "BTCEUR", "US500", "XAUUSD", "BTCUSD", "EURUSD"):
        j.set(f"view:demo:{sym}", {"symbol": sym})
    # This week's plan likes stocks best; the screens still follow the desk's focus.
    j.set("plan:demo", {"markets": {s: {"score": sc} for s, sc in
                                    (("ORCL", 9), ("TMUS", 8), ("BTCEUR", 7), ("US500", 3), ("XAUUSD", 2), ("BTCUSD", 1))}})
    got = [m["symbol"] for m in screens(j, "demo")["majors"]]
    assert got == ["US500", "XAUUSD", "BTCEUR"] or got == ["US500", "XAUUSD", "BTCUSD"]
