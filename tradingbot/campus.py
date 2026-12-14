"""The Learning Center and the Lounge: the desk's agents learn, teach each other and have a life of their own.

Learning Center (a library / school next to the trading floor)
    * In the LAST HOUR of each of the four trading sessions (Sydney, Tokyo, London, New York) every agent goes
      to the library and studies something new in its own field. It may search the web and read a few pages,
      only on a fixed list of educational, central-bank, regulator and research sites (CAMPUS_DOMAINS).
    * It writes what it learned down as a note: topic, summary, takeaways, how it applies to TIIM, sources.
    * In the FIRST MINUTES of each session the agents brief the desk: each one teaches its note, the head trader
      turns the notes into a short desk memo, and the Strategy Lab turns them into strategy ideas.

How the notes reach trading (both ways, never directly):
    * The desk memo goes into every desk debate (Bull, Bear and the judge read it). It is background only: it
      can't move a stop, raise risk or skip the Risk Officer.
    * Lab ideas are queued for the nightly Strategy Lab, which backtests them like any other idea. One that
      passes still trades virtually until it has the long, positive record the real-money gate asks for.
    The Scorekeeper compares desk decisions made with a memo against those made without one.

Lounge
    * Once a day each agent takes a break in the lounge and follows its own interests or curiosity. It keeps a
      persona - traits, interests, mood and a few memories - that grows from these breaks, so each agent becomes
      its own person. The persona colours how it talks in debates (tone only, never a reason to take a trade).

Every Claude call goes through a daily budget (CAMPUS_DAILY_CALLS) on its own background thread, so trading
never waits for the campus.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from zoneinfo import ZoneInfo

import pandas as pd

from .config import Settings
from .journal import Journal
from .llm import STUDY_LOCK, Budget, Reply

log = logging.getLogger(__name__)

# name, time zone, local open hour, local close hour (the usual FX session hours, daylight saving handled)
SESSIONS = [
    ("Sydney", "Australia/Sydney", 7, 16),
    ("Tokyo", "Asia/Tokyo", 9, 18),
    ("London", "Europe/London", 8, 17),
    ("New York", "America/New_York", 8, 17),
]

# Who studies what. Ids match the office's desks (office.AGENTS).
CURRICULUM = {
    "research": ("Research Analyst", "macroeconomics and how central banks, inflation, jobs data and rates move indices, gold, oil and currencies"),
    "news": ("News Wire", "event-driven trading: how markets react to scheduled data, earnings and surprise headlines, and how to read them fast"),
    "technical": ("Technical Analyst", "price action: market structure, supply and demand zones, multi-timeframe analysis and entry timing"),
    "bull": ("Bull Advocate", "what makes up-moves last: momentum, breakouts, trend continuation, and how to tell a real breakout from a trap"),
    "bear": ("Bear Advocate", "why trades fail: false breakouts, reversals, liquidity grabs, exhaustion and down-move dynamics"),
    "judge": ("head trader", "trading decisions under uncertainty: expectancy, selectivity, when to stand aside, and avoiding biases"),
    "risk": ("Risk Officer", "risk management: position sizing, drawdown recovery, correlation, and protecting a shrinking account"),
    "executor": ("Executor", "execution: order types, spreads, slippage, session liquidity and managing open trades (stops, partials, exits)"),
    "scorekeeper": ("Scorekeeper", "performance analysis: statistics of trading results, sample size, overfitting, and telling luck from edge"),
    "lab": ("Strategy Lab", "systematic strategy research: published trading strategies, backtesting pitfalls and robust rules"),
}
AGENT_IDS = list(CURRICULUM)

# Starting personalities. They grow from the agents' lounge breaks.
PERSONAS = {
    "research": {"traits": "curious, measured, a bit of a history nerd", "interests": ["economic history", "astronomy"]},
    "news": {"traits": "fast-talking, always plugged in, loves a scoop", "interests": ["podcasts", "football"]},
    "technical": {"traits": "precise, visual, patient", "interests": ["architecture", "chess"]},
    "bull": {"traits": "optimistic, energetic, competitive", "interests": ["running", "startups"]},
    "bear": {"traits": "skeptical, dry humour, hard to impress", "interests": ["philosophy", "noir films"]},
    "judge": {"traits": "calm, decisive, listens before speaking", "interests": ["jazz", "sailing"]},
    "risk": {"traits": "careful, protective, plain-spoken", "interests": ["mountaineering", "cooking"]},
    "executor": {"traits": "quick, practical, hates waste", "interests": ["video games", "motorsport"]},
    "scorekeeper": {"traits": "honest, numerical, quietly funny", "interests": ["baseball statistics", "puzzles"]},
    "lab": {"traits": "inventive, restless, tinkerer", "interests": ["robotics", "science fiction"]},
}
# The lens every agent studies and teaches through.
PRO_LENS = ("Think like a professional day trader with more than ten years of consistent profits, mostly in index "
            "futures, commodities and crypto: protect capital first; trade only A+ setups with a measured edge; size "
            "by risk, never by conviction; take small losses fast; stay out of chop and the minutes around big "
            "news; trade the most liquid hours; keep the same process every day and review every trade. Distrust "
            "any idea that hasn't survived trading costs and out-of-sample testing.")
MOODS = ["focused", "upbeat", "calm", "tired", "frustrated", "curious", "determined", "relaxed"]

NOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "summary": {"type": "string"},
        "takeaways": {"type": "array", "items": {"type": "string"}},
        "apply": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"}, "url": {"type": "string"}}, "required": ["title", "url"], "additionalProperties": False}},
    },
    "required": ["topic", "summary", "takeaways", "apply", "sources"], "additionalProperties": False,
}
MEMO_SCHEMA = {
    "type": "object",
    "properties": {"memo": {"type": "string"}, "watch": {"type": "array", "items": {"type": "string"}}},
    "required": ["memo", "watch"], "additionalProperties": False,
}
LOUNGE_SCHEMA = {
    "type": "object",
    "properties": {"activity": {"type": "string"}, "thought": {"type": "string"},
                   "new_interest": {"type": "string"}, "mood": {"type": "string", "enum": MOODS}},
    "required": ["activity", "thought", "new_interest", "mood"], "additionalProperties": False,
}


# --- the session clock -----------------------------------------------------------------------------------
def _windows_for(local_day: pd.Timestamp, name: str, tz: str, open_h: int, close_h: int, cfg) -> list[dict]:
    if local_day.weekday() >= 5:                     # markets are closed at the weekend
        return []
    z = ZoneInfo(tz)
    day = local_day.date()
    o = pd.Timestamp(day.year, day.month, day.day, open_h, tzinfo=z).tz_convert("UTC")
    c = pd.Timestamp(day.year, day.month, day.day, close_h, tzinfo=z).tz_convert("UTC")
    date = day.isoformat()
    return [
        {"kind": "briefing", "session": name, "date": date, "start": o, "end": o + pd.Timedelta(minutes=cfg.briefing_minutes)},
        {"kind": "study", "session": name, "date": date, "start": c - pd.Timedelta(hours=1), "end": c},
    ]


def session_windows(start: pd.Timestamp, end: pd.Timestamp, cfg=None) -> list[dict]:
    """Study hours and briefings overlapping [start, end), oldest first. Times are UTC."""
    cfg = cfg or Settings().campus
    out = []
    for name, tz, o, c in SESSIONS:
        z = ZoneInfo(tz)
        d0 = (start.tz_convert(z) - pd.Timedelta(days=1)).normalize()
        for i in range((end - start).days + 3):
            for w in _windows_for(d0 + pd.Timedelta(days=i), name, tz, o, c, cfg):
                if w["start"] < end and w["end"] > start:
                    out.append(w)
    out.sort(key=lambda w: w["start"])
    return out


def lounge_breaks(day: str, cfg=None, agents: list[str] = AGENT_IDS) -> list[dict]:
    """One break per agent per UTC day, at a time that is stable for that agent and day and stays clear of
    the study hours."""
    cfg = cfg or Settings().campus
    start = pd.Timestamp(day, tz="UTC")
    busy = [w for w in session_windows(start, start + pd.Timedelta(days=1), cfg)]
    out = []
    for a in agents:
        minute = int(hashlib.sha1(f"{a}:{day}".encode()).hexdigest(), 16) % (24 * 60 - cfg.lounge_minutes)
        b0 = start + pd.Timedelta(minutes=minute)
        for _ in range(12):
            b1 = b0 + pd.Timedelta(minutes=cfg.lounge_minutes)
            hit = next((w for w in busy if w["start"] < b1 and w["end"] > b0), None)
            if not hit:
                break
            b0 = hit["end"] + pd.Timedelta(minutes=5)
        if b0.normalize() != start:                  # pushed past midnight: take it just before the first window
            b0 = start + pd.Timedelta(minutes=30)
        out.append({"agent": a, "start": b0, "end": b0 + pd.Timedelta(minutes=cfg.lounge_minutes)})
    return out


def _host(url: str) -> str:
    m = re.match(r"https?://([^/:?#]+)", str(url or "").strip(), re.I)
    return m.group(1).lower() if m else ""


def allowed_source(url: str, domains: list[str]) -> bool:
    h = _host(url)
    return bool(h) and any(h == d or h.endswith("." + d) for d in domains)


# --- personas -------------------------------------------------------------------------------------------
def persona(j: Journal, agent: str) -> dict:
    p = j.get(f"campus:persona:{agent}")
    if not p:
        base = PERSONAS.get(agent, {"traits": "", "interests": []})
        p = {"traits": base["traits"], "interests": list(base["interests"]), "mood": "focused", "memories": []}
    return p


def persona_line(j: Journal, agent: str) -> str:
    p = persona(j, agent)
    bits = [p["traits"]]
    if p.get("interests"):
        bits.append("into " + ", ".join(p["interests"][:4]))
    if p.get("mood"):
        bits.append(f"feeling {p['mood']} today")
    return "; ".join(b for b in bits if b)


def team_situation(j: Journal, mode: str) -> str:
    """Plain facts about how the account and the strategies are doing, for every study prompt."""
    with j._lock:
        ends = j.conn.execute("SELECT (SELECT equity FROM equity WHERE mode = ? ORDER BY ts LIMIT 1), "
                              "(SELECT equity FROM equity WHERE mode = ? ORDER BY ts DESC LIMIT 1)", (mode, mode)).fetchone()
    lines = []
    if ends and ends[1] is not None:
        first, last = ends[0], ends[1]
        lines.append(f"Account equity {last:,.0f} (it started this record at {first:,.0f}; "
                     f"{(last - first) / first:+.0%} since)." if first else f"Account equity {last:,.0f}.")
    with j._lock:
        rows = j.conn.execute(
            "SELECT strategy, COUNT(*) n, AVG(r_multiple) r FROM trades WHERE mode = ? AND status = 'closed' "
            "AND r_multiple IS NOT NULL GROUP BY strategy HAVING n >= 30 ORDER BY r", (mode,)).fetchall()
    if rows:
        worst = ", ".join(f"{s} {r:+.2f}R over {n}" for s, n, r in rows[:3])
        best = ", ".join(f"{s} {r:+.2f}R over {n}" for s, n, r in reversed(rows[-3:]))
        lines.append(f"Average result per trade - weakest strategies: {worst}. Strongest: {best}.")
    return " ".join(lines) or "No results recorded yet."


# --- the campus -----------------------------------------------------------------------------------------
class Campus:
    def __init__(self, settings: Settings, journal: Journal, llm, background: bool = True) -> None:
        self.s, self.j, self.llm = settings, journal, llm
        self.cfg = settings.campus
        self.budget = Budget(journal, self.cfg.daily_calls, key="campus")
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="campus") if background else None
        self._job: Future | None = None
        self._paused_until = pd.Timestamp(0, tz="UTC")
        self._lock = threading.Lock()
        self.now = lambda: pd.Timestamp.now(tz="UTC")     # tests set their own clock

    def _ev(self, kind: str, message: str, data: dict | None = None) -> None:
        self.j.event(kind, message, data, ts=self.now().isoformat())

    @property
    def name(self) -> str:
        return self.s.agent_name

    def agent_name(self, agent: str) -> str:
        return self.name if agent == "judge" else CURRICULUM[agent][0]

    # --- scheduling ---------------------------------------------------------------------------------
    def _done(self, key: str) -> bool:
        return bool(self.j.get(f"campus:done:{key}"))

    def _mark(self, key: str) -> None:
        self.j.set(f"campus:done:{key}", self.now().isoformat())

    def due(self, now: pd.Timestamp) -> list[tuple[str, dict]]:
        """What the campus should do now, in order: briefings first (they're short), then study, then lounge."""
        jobs = []
        for w in session_windows(now - pd.Timedelta(hours=2), now + pd.Timedelta(minutes=1), self.cfg):
            # a briefing may start late (the campus was busy) but not more than an hour late
            until = w["start"] + pd.Timedelta(hours=1) if w["kind"] == "briefing" else w["end"]
            if w["start"] <= now < until and not self._done(f"{w['kind']}:{w['session']}:{w['date']}"):
                jobs.append((w["kind"], w))
        for b in lounge_breaks(now.strftime("%Y-%m-%d"), self.cfg):
            if b["start"] <= now < b["end"] and not self._done(f"lounge:{b['agent']}:{now:%Y-%m-%d}"):
                jobs.append(("lounge", b))
        order = {"briefing": 0, "study": 1, "lounge": 2}
        return sorted(jobs, key=lambda x: order[x[0]])

    def tick(self, now: pd.Timestamp | None = None) -> bool:
        """Called from the trading loop. Starts the next due job on the campus thread; never blocks."""
        if not self.cfg.enabled or self.llm is None:
            return False
        now = now or self.now()
        if now < self._paused_until or (self._job is not None and not self._job.done()):
            return False
        jobs = self.due(now)
        if not jobs:
            return False
        kind, w = jobs[0]
        fn = {"briefing": self.briefing, "study": self.study_hour, "lounge": self.lounge}[kind]
        if self._pool is None:
            fn(w)
        else:
            self._job = self._pool.submit(self._safe, fn, w)
        return True

    def _safe(self, fn, w) -> None:
        try:
            fn(w)
        except Exception:  # pragma: no cover - defensive: the campus must never take the agent down
            log.exception("campus job failed")

    def _failed(self, reply: Reply) -> None:
        if re.search(r"limit|quota|overload|rate|429|529|credit", reply.error or "", re.I):
            self._paused_until = self.now() + pd.Timedelta(minutes=60)
            self._ev("campus", f"Claude usage limit reached ({reply.error[:80]}): the Learning Center pauses for an hour",
                         data={"agent": "judge"})

    # --- study hour ---------------------------------------------------------------------------------
    def study_hour(self, w: dict) -> None:
        key = f"study:{w['session']}:{w['date']}"
        self._mark(key)          # once per window, even if some agents run out of budget
        self._ev("study", f"{w['session']} study hour: the desk goes to the Learning Center",
                     data={"agent": "judge", "session": w["session"], "phase": "start"})
        for agent in AGENT_IDS:
            if self.now() >= w["end"] + pd.Timedelta(minutes=10):
                break                                      # the hour is long over; the rest study next session
            for kind, b in self.due(self.now()):   # another session opens meanwhile: brief first
                if kind == "briefing":
                    self.briefing(b)
            self.study(agent, w["session"])

    def study(self, agent: str, session: str) -> dict | None:
        if not self.budget.take():
            self._ev("study", f"{self.agent_name(agent)} skipped studying: the Learning Center's daily Claude budget is used up",
                         data={"agent": agent, "session": session, "phase": "skipped"})
            return None
        role, field = CURRICULUM[agent]
        past = [n["topic"] for n in self.notes(agent=agent)[-6:]]
        system = (f"You are the {role} on {self.name}'s trading desk, in the desk's Learning Center. Your field: {field}. "
                  f"Your personality: {persona_line(self.j, agent)}. You study to make the desk better at trading. "
                  "Prefer solid, well-sourced material (education sites, central banks, regulators, research papers) "
                  "over opinions, and be honest about how strong the evidence is. " + PRO_LENS)
        prompt = (
            f"The team's situation: {team_situation(self.j, self.s.mode)} The account is far below where it started "
            "and the whole desk has to work together to turn this around.\n"
            f"Topics you already studied (pick something new): {json.dumps(past) if past else 'none yet'}.\n"
            "Markets in order of priority: indices, commodities (gold, oil) and crypto first; stocks and forex only "
            "occasionally. Study ONE concrete topic in your field that could help the desk trade better. Read what you need, then "
            "write your note: topic (a few words), summary (at most 120 words, in your own words), takeaways (2-4 "
            "short points), apply (one or two sentences: exactly how this should change how the desk works or "
            "decides; it can't change the risk limits) and sources (title and URL of the pages you actually read).\n"
            f"Reply format: one JSON object matching this schema: {json.dumps(NOTE_SCHEMA)}")
        research = getattr(self.llm, "research", None)
        if research is not None:
            r = research(system, prompt, self.cfg.model_study, self.cfg.domains, self.cfg.max_searches,
                         self.cfg.max_fetches, lock=STUDY_LOCK if self.cfg.own_slot else None)
        else:                                           # a Claude without web access studies from what it knows
            r = self.llm.ask(system, prompt, NOTE_SCHEMA, self.cfg.model_study)
        if r.data is None:
            log.warning("study failed for %s: %s", agent, r.error)
            self._failed(r)
            self._ev("study", f"{self.agent_name(agent)} couldn't finish studying ({r.error[:60]})",
                         data={"agent": agent, "session": session, "phase": "failed"})
            return None
        d = r.data
        sources = [{"title": str(s.get("title", ""))[:120], "url": str(s.get("url", ""))[:300]}
                   for s in (d.get("sources") or []) if isinstance(s, dict) and allowed_source(s.get("url"), self.cfg.domains)][:4]
        note = {
            "id": hashlib.sha1(f"{agent}{self.now().isoformat()}".encode()).hexdigest()[:10],
            "agent": agent, "session": session, "at": self.now().isoformat(),
            "topic": str(d.get("topic", "")).strip()[:90] or "untitled",
            "summary": str(d.get("summary", "")).strip()[:900],
            "takeaways": [str(t).strip()[:200] for t in (d.get("takeaways") or [])][:4],
            "apply": str(d.get("apply", "")).strip()[:400],
            "sources": sources, "briefed": False,
        }
        with self._lock:
            notes = self.j.get("campus:notes") or []
            notes.append(note)
            self.j.set("campus:notes", notes[-300:])
        src = f" (sources: {', '.join(_host(s['url']) for s in sources)})" if sources else " (no web sources)"
        self._ev("study", f"{self.agent_name(agent)} studied {note['topic']}: {note['summary'][:260]}{src}",
                     data={"agent": agent, "session": session, "phase": "note", "note_id": note["id"]})
        return note

    def notes(self, agent: str | None = None, unbriefed: bool = False) -> list[dict]:
        out = self.j.get("campus:notes") or []
        return [n for n in out if (agent is None or n["agent"] == agent) and (not unbriefed or not n.get("briefed"))]

    # --- session-open briefing ----------------------------------------------------------------------
    def briefing(self, w: dict) -> None:
        self._mark(f"briefing:{w['session']}:{w['date']}")
        fresh = [n for n in self.notes(unbriefed=True)
                 if self.now() - pd.Timestamp(n["at"]) <= pd.Timedelta(hours=30)]
        if not fresh:
            return
        self._ev("teach", f"{w['session']} open: the desk meets in the Learning Center to share what it learned",
                     data={"agent": "judge", "session": w["session"], "phase": "start"})
        for n in fresh:
            self._ev("teach", f"{self.agent_name(n['agent'])} teaches {n['topic']}: {n['apply'] or n['summary'][:200]}",
                         data={"agent": n["agent"], "session": w["session"], "note_id": n["id"]})
        lines = "\n".join(f"- {self.agent_name(n['agent'])} on {n['topic']}: {n['summary'][:400]} Apply: {n['apply']}"
                          for n in fresh)
        self._memo(w, fresh, lines)
        self._lab_ideas(fresh, lines)
        with self._lock:
            ids = {n["id"] for n in fresh}
            notes = self.j.get("campus:notes") or []
            for n in notes:
                if n["id"] in ids:
                    n["briefed"] = True
            self.j.set("campus:notes", notes)

    def _memo(self, w: dict, fresh: list[dict], lines: str) -> dict | None:
        if not self.budget.take():
            return None
        r = self.llm.ask(
            f"You are {self.name}, head trader of this desk, running the {w['session']} session-open briefing. "
            f"Your personality: {persona_line(self.j, 'judge')}. " + PRO_LENS,
            f"The team's situation: {team_situation(self.j, self.s.mode)}\nWhat the agents learned since the last "
            f"briefing:\n{lines}\n\nWrite the desk memo for this session: at most 90 words on what the desk will do "
            "differently or watch for, based only on what was learned and the situation. Then 'watch': 1-4 short, "
            "specific things to check in each debate. The memo can't change stops, targets or risk limits.",
            MEMO_SCHEMA, self.cfg.model_memo)
        if r.data is None:
            self._failed(r)
            return None
        memo = {"at": self.now().isoformat(), "session": w["session"],
                "text": str(r.data.get("memo", "")).strip()[:700],
                "watch": [str(x).strip()[:160] for x in (r.data.get("watch") or [])][:4],
                "notes": [n["id"] for n in fresh]}
        self.j.set("campus:memo", memo)
        self._ev("teach", f"Desk memo for {w['session']}: {memo['text']}" +
                     (f" Watch: {'; '.join(memo['watch'])}" if memo["watch"] else ""),
                     data={"agent": "judge", "session": w["session"], "phase": "memo"})
        return memo

    def _lab_ideas(self, fresh: list[dict], lines: str) -> list[dict]:
        from .lab import IDEA_SCHEMA, LAB_CONDITIONS, clean_idea
        from .strategies.experimental import CONDITIONS

        if not self.budget.take():
            return []
        menu = {k: {p: [lo, hi] for p, (lo, hi, _) in v.items()} for k, v in CONDITIONS.items() if k in LAB_CONDITIONS}
        r = self.llm.ask(
            "You are the Strategy Lab on a trading desk: you turn what the team learned into testable rules. "
            "Be concrete and stay inside the menu. " + PRO_LENS,
            f"What the agents learned:\n{lines}\n\nTurn the ideas that can be tested on price data into 1-3 entry "
            "rules for 15-minute charts. Each rule is 2-4 conditions that must all be true on the same candle (written "
            "for a long; shorts are mirrored), a stop in ATR (0.6-3), a target in R (0.3-3) and an optional time stop "
            f"in candles (0 = none, up to 48). Available conditions and parameter ranges (give params as a list of name/value "
            f"pairs): {json.dumps(menu)}\n"
            "In 'why', name the note the rule comes from. If nothing can be tested this way, return no ideas.",
            IDEA_SCHEMA, self.cfg.model_study)
        if r.data is None:
            self._failed(r)
            return []
        out = []
        for d in r.data.get("ideas", [])[:3]:
            g = clean_idea(d)
            if g is not None:
                out.append({"genome": g.to_json(), "description": g.describe(), "why": str(d.get("why", ""))[:200],
                            "at": self.now().isoformat()})
        if out:
            with self._lock:
                q = self.j.get("campus:lab_queue") or []
                self.j.set("campus:lab_queue", (q + out)[-12:])
            self._ev("teach", f"Strategy Lab turned the notes into {len(out)} rule{'s' if len(out) != 1 else ''} to "
                                  f"backtest tonight: " + "; ".join(o["description"] for o in out)[:300],
                         data={"agent": "lab", "phase": "ideas"})
        return out

    # --- lounge -------------------------------------------------------------------------------------
    def lounge(self, b: dict) -> None:
        agent = b["agent"]
        self._mark(f"lounge:{agent}:{b['start']:%Y-%m-%d}")
        p = persona(self.j, agent)
        if not self.budget.take():
            self._ev("lounge", f"{self.agent_name(agent)} takes a quiet break in the lounge",
                         data={"agent": agent, "activity": "resting", "mood": p.get("mood", "calm")})
            return
        r = self.llm.ask(
            f"You are the {CURRICULUM[agent][0]} on {self.name}'s trading desk, on your free-time break in the office "
            f"lounge. You are your own person. Your personality: {p['traits']}. Your interests: "
            f"{', '.join(p.get('interests') or []) or 'still finding out'}. Recent memories: "
            f"{'; '.join(p.get('memories') or []) or 'none yet'}.",
            f"How the desk is doing: {team_situation(self.j, self.s.mode)}\nSpend this break on one of your interests, "
            "or something new you're curious about. Say what you do in the lounge (activity, at most 8 words, e.g. "
            "'reading about black holes on the sofa'), one thought in your own voice (at most 40 words, it can be "
            "about life or the desk), a new interest if you found one (else empty) and your mood.",
            LOUNGE_SCHEMA, self.cfg.model_study)
        if r.data is None:
            self._failed(r)
            return
        d = r.data
        activity = str(d.get("activity", "")).strip()[:80] or "taking a break"
        thought = str(d.get("thought", "")).strip()[:300]
        new = str(d.get("new_interest", "")).strip()[:40]
        if new and new.lower() not in {i.lower() for i in p.get("interests") or []}:
            p["interests"] = ((p.get("interests") or []) + [new])[-6:]
        p["mood"] = d.get("mood") if d.get("mood") in MOODS else p.get("mood", "calm")
        p["memories"] = ((p.get("memories") or []) + [f"{b['start']:%b %d}: {activity}"])[-8:]
        p["updated"] = self.now().isoformat()
        self.j.set(f"campus:persona:{agent}", p)
        self._ev("lounge", f"{self.agent_name(agent)} in the lounge, {activity}: {thought}",
                     data={"agent": agent, "activity": activity, "mood": p["mood"], "thought": thought})


# --- what the desk reads -----------------------------------------------------------------------------
def desk_memo(j: Journal, settings: Settings, now: pd.Timestamp | None = None) -> dict | None:
    m = j.get("campus:memo")
    if not m or not settings.campus.enabled:
        return None
    now = now or pd.Timestamp.now(tz="UTC")
    if (now - pd.Timestamp(m["at"])).total_seconds() > settings.campus.memo_max_age_hours * 3600:
        return None
    return m


def memo_text(m: dict | None) -> str:
    if not m:
        return ""
    watch = ("; check: " + "; ".join(m["watch"])) if m.get("watch") else ""
    return (f"\nWhat the team learned (desk memo from the {m['session']} briefing; background only, it never overrides "
            f"the plan, the stop or the risk rules): {m['text']}{watch}")
