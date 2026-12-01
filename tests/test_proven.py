import random

from tradingbot.news.assets import tradeable


def test_tradeable_markets():
    for s in ["AAPL", "TSLA", "US500", "USTECH", "XAUUSD", "XAGUSD", "XTIUSD", "BTCUSD", "ETHUSD"]:
        assert tradeable(s), s
    for s in ["EURUSD", "GBPJPY", "SOLUSD", "XRPUSD", "LTCUSD"]:
        assert not tradeable(s), s


def test_unproven_strategies_stay_virtual(tmp_path, monkeypatch):
    from tradingbot.config import Settings
    from tradingbot.journal import Journal
    from tradingbot.learning import Learner
    from tradingbot.strategies.base import Strategy

    monkeypatch.setenv("PROVEN_ONLY", "1")
    s = Settings()
    assert s.proven_only and s.experiments_allowed
    l = Learner(Journal(tmp_path / "j.db", mode="demo"), s.learning, s.risk, live=False, rng=random.Random(1))

    class S(Strategy):
        name = "x"
        def generate(self, ctx):
            return None

    d = l.decide(S(), {"regime": "trend"}, "AAPL", [])
    assert d.action == "shadow" and "not proven" in d.reasons[0]

    # a strategy with a long, decayed-looking streak of wins but a negative long-run record stays virtual
    for i in range(300):
        r = 3.0 if i >= 270 else (-1.0 if i % 3 else 0.5)
        tid = l.j.open_trade(mode="demo", shadow=1, symbol="AAPL", strategy="x", side="buy", status="open", opened_at="2026-01-01")
        l.j.update_trade(tid, status="closed", closed_at=f"2026-01-{1 + i // 20:02d}T{i % 20:02d}:00:00", r_multiple=r)
    l._proof_cache.clear()
    pr = l.proof("x")
    assert pr["n"] == 300 and not pr["ok"]
