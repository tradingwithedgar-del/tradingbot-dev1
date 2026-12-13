import pandas as pd
from fastapi.testclient import TestClient

from tradingbot.journal import Journal
from tradingbot.office import office_day


def _journal(tmp_path):
    j = Journal(tmp_path / "j.db", mode="demo")
    day = pd.Timestamp("2026-12-10T00:00:00+00:00")
    at = lambda h, m=0: (day + pd.Timedelta(hours=h, minutes=m)).isoformat()
    j.event("desk", "Research brief: indices calm, gold bid", ts=at(8))
    j.event("news", "[impact 3] Fed holds -> US500 up", ts=at(9))
    j.event("lesson", "divergence: stop trading when regime=range (negative edge, now shadow-only)", ts=at(10))
    j.event("error", "order failed US30 buy: rejected", ts=at(11))
    j.event("news", "yesterday's headline", ts=(day - pd.Timedelta(hours=2)).isoformat())
    desk = {"action": "take", "reason": "clean retest", "confidence": 70, "at": at(12, 1),
            "bull": {"case": "higher low holds", "conviction": 7, "key_risk": "CPI", "rebuttal": "volume falling"},
            "bear": {"case": "stretched", "conviction": 4, "key_risk": "squeeze"}, "brief": {}}
    tid = j.open_trade(shadow=0, symbol="US30", strategy="sd_reversal", side="buy", opened_at=at(12), entry=100, stop=99,
                       take_profit=103, qty=1, risk_amount=50, risk_pct=0.05, reason="demand retest", decision={"desk": desk, "why": []})
    j.event("trade", f"#{tid} OPEN sd_reversal US30 buy risk 5.0% (50.00) - demand retest", {"trade_id": tid}, ts=at(12))
    j.conn.execute("UPDATE trades SET status='closed', closed_at=?, r_multiple=3.0, outcome='target' WHERE id=?", (at(15), tid))
    blocked = dict(desk, action="half")
    j.open_trade(shadow=1, symbol="XAUUSD", strategy="divergence", side="sell", opened_at=at(13), entry=1, stop=2,
                 take_profit=0, qty=0, risk_amount=0, risk_pct=0, reason="bearish divergence",
                 decision={"desk": blocked, "why": ["price moved 0.7 ATR while the desk debated"]})
    j.conn.commit()
    return j


def test_office_routes_every_task_to_its_desk(tmp_path):
    d = office_day(_journal(tmp_path), "demo", "2026-12-10")
    by = {}
    for t in d["tasks"]:
        by.setdefault(t["agent"], []).append(t["title"])
    assert any(x.startswith("Research brief") for x in by["research"])
    assert by["news"] == ["[impact 3] Fed holds -> US500 up"]          # yesterday's headline is not on this day
    assert len(by["technical"]) == 2 and len(by["bull"]) == 2 and len(by["bear"]) == 2
    assert any("Verdict TAKE" in x for x in by["judge"])
    assert any(x.startswith("Sized US30") for x in by["risk"]) and any(x.startswith("Blocked XAUUSD") for x in by["risk"])
    assert any(x.startswith("Placed order") for x in by["executor"]) and any("order failed" in x for x in by["executor"])
    assert any("+3.00R" in x for x in by["scorekeeper"]) and any(x.startswith("divergence: stop") for x in by["scorekeeper"])
    counts = {a["id"]: a["tasks_today"] for a in d["agents"]}
    assert counts["lab"] == 0 and next(a for a in d["agents"] if a["id"] == "lab")["status"] == "away"
    assert [t["ts"] for t in d["tasks"]] == sorted(t["ts"] for t in d["tasks"])


def test_office_board_has_the_debate_brief_and_standup(tmp_path):
    d = office_day(_journal(tmp_path), "demo", "2026-12-10", agent_name="NOVA")
    kinds = [t["kind"] for t in d["threads"]]
    assert kinds.count("debate") == 2 and "brief" in kinds and "standup" in kinds
    debate = next(t for t in d["threads"] if t["kind"] == "debate" and t["outcome"] is not None)
    speakers = [p["agent"] for p in debate["posts"]]
    assert speakers == ["technical", "bull", "bear", "bull", "judge", "risk", "scorekeeper"]
    assert debate["outcome"] == 3.0 and debate["verdict"] == "take"
    assert next(a for a in d["agents"] if a["id"] == "judge")["name"] == "NOVA"
    hist = {h["day"]: h["counts"] for h in d["history"]}
    assert len(hist) == 14 and hist["2026-12-10"]["technical"] == 2 and hist["2026-12-09"].get("news") == 1


def test_office_day_follows_the_viewers_time_zone(tmp_path):
    j = _journal(tmp_path)
    # 22:00 UTC on Dec 9 is Dec 10 in Tokyo (UTC+9): the headline belongs to the Tokyo viewer's Dec 10
    tokyo = office_day(j, "demo", "2026-12-10", tz_minutes=540)
    assert any(t["title"] == "yesterday's headline" for t in tokyo["tasks"])


def test_office_page_and_api(tmp_path, monkeypatch):
    from tradingbot.dashboard.app import create_app

    _journal(tmp_path)
    c = TestClient(create_app(tmp_path / "j.db"))
    assert c.get("/office").status_code == 200 and "Trading Desk" in c.get("/office").text
    assert c.get("/officesim.js").status_code == 200 and "OfficeSim" in c.get("/officesim.js").text
    assert "Trading Desk" not in c.get("/").text and c.get("/dashboard").status_code == 200
    r = c.get("/api/office", params={"mode": "demo", "day": "2026-12-10"})
    assert r.status_code == 200 and r.json()["day"] == "2026-12-10"
    assert c.get("/api/office", params={"mode": "demo", "day": "nope"}).status_code == 400
    monkeypatch.setenv("DASHBOARD_HOME", "office")
    assert "Trading Desk" in TestClient(create_app(tmp_path / "j.db")).get("/").text
