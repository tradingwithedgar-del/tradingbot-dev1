"""The virtual trading desk ("office"): who on the desk did what on a given day.

Read-only. Everything comes from the journal the agents already write (events, trades, desk debates, the Lab
report), so nothing here changes how TIIM trades. Each journal entry is routed to the agent whose job it was.
"""
from __future__ import annotations

import json
import re
from collections import Counter

import pandas as pd

from .news.assets import asset_class
from .journal import Journal

# Desk layout: id, name, role, what it runs on, seat colour (dashboard palette slot)
AGENTS = [
    {"id": "research", "name": "Research Analyst", "role": "Macro and news backdrop per market, every 2 h", "runs": "Claude", "color": "s1"},
    {"id": "news", "name": "News Wire", "role": "Reads headlines, the calendar and earnings", "runs": "Claude / code", "color": "s7"},
    {"id": "technical", "name": "Technical Analyst", "role": "Finds setups on every 15m candle", "runs": "code", "color": "s3"},
    {"id": "bull", "name": "Bull Advocate", "role": "Argues price goes up", "runs": "Claude", "color": "s6"},
    {"id": "bear", "name": "Bear Advocate", "role": "Argues price goes down", "runs": "Claude", "color": "s8"},
    {"id": "judge", "name": "{agent}", "role": "Head trader and judge: take, half or skip", "runs": "Claude", "color": "s4"},
    {"id": "risk", "name": "Risk Officer", "role": "Sizes every trade or blocks it", "runs": "code", "color": "s2"},
    {"id": "executor", "name": "Executor", "role": "Places orders and manages open trades", "runs": "code", "color": "s5"},
    {"id": "scorekeeper", "name": "Scorekeeper", "role": "Grades trades and agents, learns lessons", "runs": "code", "color": "s1"},
    {"id": "lab", "name": "Strategy Lab", "role": "Builds and tests new strategies nightly", "runs": "code + Claude", "color": "s3"},
]
AGENT_IDS = [a["id"] for a in AGENTS]

# Journal event kind -> desk that did it
EVENT_ROUTES = {
    "news": "news", "earnings": "news",
    "manage": "executor",
    "lesson": "scorekeeper", "tuning": "scorekeeper",
    "evolution": "lab", "lab": "lab", "backtest": "lab", "approval_needed": "lab",
    "halt": "risk",
    "plan": "judge", "start": "judge", "resume": "judge", "handover": "judge",
}


def _ts(value) -> pd.Timestamp | None:
    if not value:
        return None
    try:
        t = pd.Timestamp(value)
    except (ValueError, TypeError):
        return None
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _task(agent: str, ts, title: str, detail: str = "", level: str = "info", **extra) -> dict:
    t = _ts(ts)
    return {"agent": agent, "ts": t.isoformat() if t is not None else None, "title": title, "detail": detail,
            "level": level, **extra}


CAMPUS_KINDS = ("study", "teach", "lounge", "campus")


def _data(e: dict) -> dict:
    d = e.get("data")
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except ValueError:
            d = None
    return d if isinstance(d, dict) else {}


def _route_event(e: dict) -> str:
    kind, msg = e.get("kind") or "", e.get("message") or ""
    if kind in CAMPUS_KINDS:
        who = _data(e).get("agent")
        return who if who in AGENT_IDS else "judge"
    if kind == "desk":
        return "research" if msg.startswith("Research brief") else "judge"
    if kind == "trade":
        return "executor" if " OPEN " in msg or "closed by you" in msg else "scorekeeper"
    if kind == "error":
        return "executor" if "order failed" in msg else "judge"
    return EVENT_ROUTES.get(kind, "scorekeeper" if "closed" in msg else "judge")


def _event_level(e: dict) -> str:
    kind, msg = e.get("kind") or "", e.get("message") or ""
    if kind in ("error", "halt") or "usage limit" in msg:
        return "error"
    if kind in ("approval_needed", "lesson"):
        return "warn"
    return "info"


def _event_title(e: dict, limit: int = 110) -> str:
    msg = " ".join((e.get("message") or "").split())
    return msg if len(msg) <= limit else msg[:limit].rsplit(" ", 1)[0] + "..."


def _side(t: dict) -> str:
    return f"{t['symbol']} {t['side']}"


def _trade_tasks(t: dict, start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    """Tasks a trade created for each desk on the day: setup, debate, verdict, sizing, grading."""
    out = []
    dec = t.get("decision") or {}
    desk = dec.get("desk") or {}
    opened, closed = _ts(t.get("opened_at")), _ts(t.get("closed_at"))
    ref = {"trade_id": t["id"], "symbol": t["symbol"]}
    if opened is not None and start <= opened < end:
        virtual = " (virtual)" if t["shadow"] else ""
        out.append(_task("technical", opened, f"Setup: {_side(t)} · {t['strategy']}{virtual}", t.get("reason") or "", **ref))
        at = desk.get("at") or opened
        for side in ("bull", "bear"):
            case = desk.get(side) or {}
            if case.get("case"):
                out.append(_task(side, at, f"Argued {_side(t)} · conviction {case.get('conviction', 0)}/10",
                                 case["case"], **ref))
        if desk.get("action") in ("take", "half", "skip"):
            lvl = "warn" if desk["action"] == "skip" else "info"
            out.append(_task("judge", at, f"Verdict {desk['action'].upper()} on {_side(t)} ({desk.get('confidence', 0)}%)",
                             desk.get("reason") or "", lvl, **ref))
        if not t["shadow"]:
            out.append(_task("risk", opened, f"Sized {_side(t)} at {(t.get('risk_pct') or 0):.1%} risk",
                             f"stop {t.get('stop')}, target {t.get('take_profit')}, qty {t.get('qty')}", **ref))
        elif desk.get("action") in ("take", "half") and dec.get("why"):
            out.append(_task("risk", opened, f"Blocked {_side(t)}: kept virtual", str(dec["why"][-1]), "warn", **ref))
    if t.get("status") == "closed" and closed is not None and start <= closed < end:
        r = t.get("r_multiple") or 0.0
        tags = ", ".join((t.get("postmortem") or {}).get("tags", [])[:4])
        virtual = " (virtual)" if t["shadow"] else ""
        out.append(_task("scorekeeper", closed, f"Graded #{t['id']} {_side(t)}{virtual}: {r:+.2f}R",
                         f"{t.get('outcome') or ''}{' · ' + tags if tags else ''}",
                         "good" if r > 0 else "bad", r=r, **ref))
    return out


def _thread_for(t: dict, agent_name: str) -> dict | None:
    desk = (t.get("decision") or {}).get("desk") or {}
    if not desk or not (desk.get("bull") or desk.get("action") in ("take", "half", "skip")):
        return None
    posts = [{"agent": "technical", "text": f"{t['strategy']} setup on {_side(t)}: {t.get('reason') or ''}",
              "ts": t.get("opened_at")}]
    bias = ((desk.get("brief") or {}).get("markets") or {}).get(t["symbol"]) if isinstance(desk.get("brief"), dict) else None
    if bias:
        posts.append({"agent": "research", "text": f"Backdrop for {t['symbol']}: {bias.get('bias')} "
                      f"({bias.get('confidence', 0)}%). {bias.get('drivers', '')}", "ts": desk.get("at")})
    for side in ("bull", "bear"):
        case = desk.get(side) or {}
        if case.get("case"):
            posts.append({"agent": side, "text": case["case"] + (f" Key risk: {case['key_risk']}" if case.get("key_risk") else ""),
                          "meta": f"conviction {case.get('conviction', 0)}/10", "ts": desk.get("at")})
    for side in ("bull", "bear"):
        reb = (desk.get(side) or {}).get("rebuttal")
        if reb:
            posts.append({"agent": side, "text": reb, "meta": "rebuttal", "ts": desk.get("at")})
    if desk.get("action") in ("take", "half", "skip"):
        posts.append({"agent": "judge", "text": f"{desk['action'].upper()}. {desk.get('reason') or ''}",
                      "meta": f"confidence {desk.get('confidence', 0)}%", "ts": desk.get("at")})
    else:
        posts.append({"agent": "judge", "text": desk.get("reason") or f"{agent_name} decided alone.", "ts": desk.get("at")})
    why = (t.get("decision") or {}).get("why") or []
    if t["shadow"]:
        posts.append({"agent": "risk", "text": "Kept virtual: " + (str(why[-1]) if why else "not a real trade"), "ts": t.get("opened_at")})
    else:
        posts.append({"agent": "risk", "text": f"Approved at {(t.get('risk_pct') or 0):.1%} risk, stop {t.get('stop')}, "
                      f"target {t.get('take_profit')}.", "ts": t.get("opened_at")})
    if t.get("status") == "closed":
        r = t.get("r_multiple") or 0.0
        posts.append({"agent": "scorekeeper", "text": f"Closed {r:+.2f}R ({t.get('outcome') or 'closed'}). "
                      + ("The judge's call was right." if (r > 0) == (desk.get("action") != "skip") else
                         "The judge's call was wrong."), "ts": t.get("closed_at")})
    return {"id": f"trade-{t['id']}", "kind": "debate", "trade_id": t["id"], "title": f"{_side(t)} · {t['strategy']}",
            "ts": desk.get("at") or t.get("opened_at"), "outcome": t.get("r_multiple") if t.get("status") == "closed" else None,
            "verdict": desk.get("action"), "shadow": bool(t["shadow"]), "posts": posts}


def _standup(tasks: list[dict], agents: list[dict]) -> list[dict]:
    lines = []
    for a in agents:
        mine = [t for t in tasks if t["agent"] == a["id"]]
        if not mine:
            continue
        bad = sum(1 for t in mine if t["level"] in ("error", "warn"))
        text = f"{len(mine)} task{'s' if len(mine) != 1 else ''} today" + (f", {bad} flagged" if bad else "") \
            + f". Latest: {mine[-1]['title']}"
        lines.append({"agent": a["id"], "text": text})
    return lines


def office_day(j: Journal, mode: str, day: str | None = None, tz_minutes: int = 0, agent_name: str = "TIIM",
               history_days: int = 14) -> dict:
    """Everything the desk did on `day` (YYYY-MM-DD in the viewer's time zone, UTC offset `tz_minutes`)."""
    offset = pd.Timedelta(minutes=tz_minutes)
    now = pd.Timestamp.now(tz="UTC")
    local_today = (now + offset).normalize().tz_localize(None)
    d = pd.Timestamp(day) if day else local_today
    start = (d - offset).tz_localize("UTC")
    end = start + pd.Timedelta(days=1)
    agents = [dict(a, name=a["name"].replace("{agent}", agent_name)) for a in AGENTS]

    lo, hi = (start - pd.Timedelta(days=1)).isoformat()[:10], (end + pd.Timedelta(days=1)).isoformat()[:10]
    with j._lock:
        rows = j.conn.execute("SELECT * FROM events WHERE mode = ? AND ts >= ? AND ts < ? ORDER BY id",
                              (mode, lo, hi + "~")).fetchall()
    tasks = []
    for r in rows:
        e = dict(r)
        t = _ts(e["ts"])
        if t is None or not (start <= t < end):
            continue
        # trade opens/closes and desk verdicts are covered in more detail from the trades table
        if e["kind"] in ("trade", "desk") and not e["message"].startswith(("Research brief", "Claude usage")) \
                and "closed by you" not in e["message"]:
            if " OPEN " in e["message"]:
                data = json.loads(e["data"]) if e.get("data") else {}
                tasks.append(_task("executor", t, "Placed order " + e["message"].split(" OPEN ", 1)[1].split(" - ")[0],
                                   e["message"], trade_id=(data or {}).get("trade_id")))
            continue
        if e["kind"] in ("win", "loss", "breakeven", "shadow"):
            continue
        extra = {}
        if e["kind"] in CAMPUS_KINDS:
            ed = _data(e)
            extra = {k: ed[k] for k in ("session", "phase", "activity", "mood", "note_id") if ed.get(k)}
        tasks.append(_task(_route_event(e), t, _event_title(e, 160 if e["kind"] in CAMPUS_KINDS else 110), e["message"],
                           _event_level(e), kind=e["kind"], **extra))

    trades = j.trades("mode = ? AND ((opened_at >= ? AND opened_at < ?) OR (closed_at >= ? AND closed_at < ?))",
                      (mode, lo, hi + "~", lo, hi + "~"), order="id")
    threads = []
    for t in trades:
        tasks.extend(_trade_tasks(t, start, end))
        opened = _ts(t.get("opened_at"))
        if opened is not None and start <= opened < end:
            th = _thread_for(t, agent_name)
            if th:
                threads.append(th)

    # Research briefs and Lab runs as board posts
    for task in tasks:
        if task["agent"] == "research" and task["title"].startswith("Research brief"):
            threads.append({"id": f"brief-{task['ts']}", "kind": "brief", "title": "Market brief", "ts": task["ts"],
                            "posts": [{"agent": "research", "text": task["detail"].removeprefix("Research brief: "),
                                       "ts": task["ts"]}]})
        elif task["agent"] == "lab" and task.get("kind") == "lab":
            threads.append({"id": f"lab-{task['ts']}", "kind": "lab", "title": "Strategy Lab nightly run", "ts": task["ts"],
                            "posts": [{"agent": "lab", "text": task["detail"], "ts": task["ts"]}]})
        elif task.get("kind") == "plan" and "Weekly briefing" in task["detail"]:
            threads.append({"id": f"plan-{task['ts']}", "kind": "plan", "title": "Weekly plan briefing", "ts": task["ts"],
                            "posts": [{"agent": "judge", "text": task["detail"], "ts": task["ts"]}]})
    threads.extend(_campus_threads(tasks, start))
    brief = j.get("desk:brief") or {}
    bt = _ts(brief.get("at"))
    if bt is not None and start <= bt < end:   # the latest brief carries per-market detail; enrich its post
        for th in threads:
            if th["kind"] == "brief" and abs((_ts(th["ts"]) - bt).total_seconds()) < 600:
                th["posts"][0]["text"] = brief.get("overview") or th["posts"][0]["text"]
                th["markets"] = brief.get("markets") or {}

    tasks.sort(key=lambda x: x["ts"] or "")
    threads.sort(key=lambda x: x["ts"] or "", reverse=True)

    counts = Counter(task["agent"] for task in tasks)
    standup = _standup(tasks, agents)
    if standup:
        threads.append({"id": "standup", "kind": "standup", "title": "Daily stand-up", "ts": start.isoformat(),
                        "posts": [{"agent": s["agent"], "text": s["text"], "ts": None} for s in standup]})

    last_seen = {}
    for task in tasks:
        last_seen[task["agent"]] = task["ts"]
    for a in agents:
        a["tasks_today"] = counts[a["id"]]
        a["last_task"] = next((x for x in reversed(tasks) if x["agent"] == a["id"]), None)
        lt = _ts(last_seen.get(a["id"]))
        if lt is not None and (now - lt) <= pd.Timedelta(minutes=30):
            a["status"] = "working"
        elif a["tasks_today"]:
            a["status"] = "done" if end <= now else "idle"
        else:
            a["status"] = "away"

    return {"day": d.strftime("%Y-%m-%d"), "is_today": d == local_today, "start": start.isoformat(), "end": end.isoformat(),
            "now": now.isoformat(), "agents": agents, "tasks": tasks, "threads": threads,
            "campus": campus_day(j, start, end), "screens": screens(j, mode),
            "history": office_history(j, mode, d, offset, history_days)}


def office_history(j: Journal, mode: str, day: pd.Timestamp, offset: pd.Timedelta, days: int) -> list[dict]:
    """Tasks per agent per day for the `days` days up to `day`, for the activity strip (approximate: events + trades)."""
    first = (day - pd.Timedelta(days=days - 1) - offset).tz_localize("UTC")
    last = (day + pd.Timedelta(days=1) - offset).tz_localize("UTC")
    lo, hi = first.isoformat()[:10], (last + pd.Timedelta(days=1)).isoformat()[:10] + "~"
    out = {(day - pd.Timedelta(days=i)).strftime("%Y-%m-%d"): Counter() for i in range(days)}

    def bucket(ts) -> str | None:
        t = _ts(ts)
        if t is None or not (first <= t < last):
            return None
        return (t + offset).strftime("%Y-%m-%d")

    with j._lock:
        rows = j.conn.execute("SELECT ts, kind, message, data FROM events WHERE mode = ? AND ts >= ? AND ts < ?",
                              (mode, lo, hi)).fetchall()
        trows = j.conn.execute("SELECT opened_at, closed_at, shadow, decision FROM trades WHERE mode = ? AND "
                               "((opened_at >= ? AND opened_at < ?) OR (closed_at >= ? AND closed_at < ?))",
                               (mode, lo, hi, lo, hi)).fetchall()
    for ts, kind, msg, data in rows:
        b = bucket(ts)
        if b is None or kind in ("trade", "desk", "win", "loss", "breakeven", "shadow") and not \
                (msg or "").startswith(("Research brief", "Claude usage")):
            continue
        out[b][_route_event({"kind": kind, "message": msg, "data": data})] += 1
    for opened, closed, shadow, decision in trows:
        b = bucket(opened)
        if b:
            out[b]["technical"] += 1
            if not shadow:
                out[b]["risk"] += 1
                out[b]["executor"] += 1
            if decision and '"desk"' in decision and '"bull"' in decision:
                out[b]["bull"] += 1
                out[b]["bear"] += 1
                out[b]["judge"] += 1
        b = bucket(closed)
        if b:
            out[b]["scorekeeper"] += 1
    return [{"day": k, "counts": dict(v)} for k, v in sorted(out.items())]


# --- Learning Center, Lounge and the trading-floor screens ----------------------------------------------
def _campus_threads(tasks: list[dict], start: pd.Timestamp) -> list[dict]:
    """Board posts: each study hour's notes, each session-open briefing, and the day's lounge talk."""
    groups: dict[str, dict] = {}
    for t in tasks:
        kind = t.get("kind")
        if kind == "study" and t.get("phase") == "note":
            key, title, tk = f"class-{t.get('session')}", f"Learning Center: {t.get('session')} study hour", "class"
        elif kind == "teach":
            key, title, tk = f"teach-{t.get('session') or 'open'}", f"{t.get('session') or 'Session'} open briefing", "class"
        elif kind == "lounge":
            key, title, tk = "lounge", "Lounge", "lounge"
        else:
            continue
        th = groups.setdefault(key, {"id": f"{key}-{start:%Y%m%d}", "kind": tk, "title": title, "ts": t["ts"], "posts": []})
        th["posts"].append({"agent": t["agent"], "text": t["detail"], "ts": t["ts"]})
        th["ts"] = max(th["ts"] or "", t["ts"] or "")
    return list(groups.values())


def campus_day(j: Journal, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    """The day's study hours and briefings, lounge breaks, each agent's persona, the latest memo and notes."""
    from .campus import AGENT_IDS as CAMPUS_AGENTS, lounge_breaks, persona, session_windows
    from .config import Settings

    cfg = Settings().campus
    iso = lambda w: dict(w, start=w["start"].isoformat(), end=w["end"].isoformat())
    windows = [iso(w) for w in session_windows(start, end, cfg)]
    days = {start.strftime("%Y-%m-%d"), (end - pd.Timedelta(seconds=1)).strftime("%Y-%m-%d")}
    lounge = [iso(b) for dd in sorted(days) for b in lounge_breaks(dd, cfg) if b["start"] < end and b["end"] > start]
    notes = (j.get("campus:notes") or [])[-12:]
    return {"enabled": cfg.enabled, "windows": windows, "lounge": lounge,
            "personas": {a: persona(j, a) for a in CAMPUS_AGENTS}, "memo": j.get("campus:memo"),
            "notes": [{k: n.get(k) for k in ("agent", "session", "at", "topic", "summary", "apply", "sources")} for n in notes]}


MAJORS_FALLBACK = ["US500", "USTECH", "XAUUSD", "US30", "XTIUSD", "BTCUSD", "ETHUSD", "EURUSD"]
# The three big screens: the desk's focus is indices, commodities and crypto, so one screen each.
SCREEN_GROUPS = (("index",), ("gold", "metal", "oil", "gas"), ("crypto",))


def screens(j: Journal, mode: str) -> dict:
    """Which charts the trading floor's screens show: the market the desk is trading or watching right now,
    and the three markets of most interest this week (the weekly plan's top priorities)."""
    with j._lock:
        have = [r[0].split(":", 2)[2] for r in
                j.conn.execute("SELECT key FROM kv WHERE key LIKE ?", (f"view:{mode}:%",)).fetchall()]
    if not have:
        return {"now": None, "majors": []}
    avail = set(have)
    now = None
    for where, why in (("status='open' AND shadow=0", "real trade open"), ("status='open' AND shadow=1", "virtual trade open"),
                       ("1=1", "latest setup")):
        t = j.trades(f"mode=? AND {where}", (mode,), order="id DESC", limit=1)
        if t and t[0]["symbol"] in avail:
            now = {"symbol": t[0]["symbol"], "why": f"{why}: {t[0]['side']} ({t[0]['strategy']})"}
            break
    book = j.get(f"plan:{mode}") or {}
    ranked = []
    notes = book.get("notes") or {}
    for sym, p in (book.get("markets") or {}).items():
        if sym not in avail:
            continue
        m = re.match(r"\(priority (\d)\)", notes.get(sym, ""))
        ranked.append((int(m.group(1)) if m else 2, -abs(p.get("score") or 0), sym,
                       (p.get("summary") or "").strip()[:120]))
    ranked.sort()
    majors = [{"symbol": sym, "why": why or "top of this week's plan"} for _, _, sym, why in ranked]
    for sym in MAJORS_FALLBACK + have:
        if sym in avail and all(m["symbol"] != sym for m in majors):
            majors.append({"symbol": sym, "why": "major market"})
    if now is None:
        now = dict(majors[0], why="most watched this week") if majors else None
    pool = [m for m in majors if not now or m["symbol"] != now["symbol"]]
    picked = []
    for group in SCREEN_GROUPS:                    # best-ranked index, commodity and crypto, in that order
        m = next((m for m in pool if asset_class(m["symbol"]) in group and m not in picked), None)
        if m:
            picked.append(m)
    majors = (picked + [m for m in pool if m not in picked])[:3]
    return {"now": now, "majors": majors}
