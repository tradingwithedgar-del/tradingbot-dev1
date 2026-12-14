"""Intraday strategies taken from published day-trading research (December 2026 review; sources in
docs/DAY_TRADING_RESEARCH.md). Weighted to indices, commodities and crypto.

Like every strategy they are NOT assumed to work on this account: they trade virtually until their own results
pass the proven-only gate (100 results with a positive edge), and the published edges are small (a few basis
points a trade after costs), so most of them may never qualify on CFD spreads. That is the gate's job.

noise_breakout - "Beat the Market" intraday momentum (Zarattini, Aziz & Barbon 2024; replicated on ES and NQ
    futures by Quantitativo 2025, Sharpe ~0.9-1.7 after costs, ~37% winners paid ~2:1). Each time of day has a
    "noise area": the average move from the open seen at that time over the last 14 sessions. A close outside
    it, checked on the hour and half hour, means real buying/selling pressure: trade in its direction, stop
    back inside the area or beyond VWAP, flat at the close.
late_day_momentum - market intraday momentum (Gao, Han, Li & Zhou 2018; Baltussen, Da, Lammers & Martens 2021,
    60+ futures on equities, bonds, commodities and currencies, 1974-2020): the move from yesterday's close to
    30 minutes before today's close predicts the last 30 minutes, because option dealers and leveraged ETFs
    hedge in the direction of the day's move. Bigger moves predict more. Held only for the last half hour.
eia_oil_momentum - on Wednesdays, crude oil's reaction to the 10:30 ET EIA inventory report tends to continue
    into the last half hour before the 14:30 ET settlement (Indriawan, Lien, Wen & Xu 2021).
crypto_evening_seasonality - Bitcoin returns were concentrated in 21:00-23:00 UTC, more so in uptrends
    (Quantpedia 2023, 2015-2023 data). Newer work finds Bitcoin's intraday clock moved toward New York hours
    after the 2024 spot ETFs, so this one is the most likely to have faded; the gate will tell.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..analysis.context import MarketContext
from .base import Param, Signal, Strategy

NY = "America/New_York"
BAR = pd.Timedelta(minutes=15)


def _ends(df: pd.DataFrame, tz: str) -> pd.DatetimeIndex:
    """Each candle's CLOSE time in `tz` (the index holds candle open times)."""
    idx = df.index if df.index.tz is not None else df.index.tz_localize("UTC")
    return (idx + BAR).tz_convert(tz)


def _mins(t: pd.Timestamp) -> int:
    return t.hour * 60 + t.minute


def _closes_at(df: pd.DataFrame, ends: pd.DatetimeIndex, minute: int) -> dict:
    """date -> close of the candle that closes at `minute` (minutes after midnight, local)."""
    hit = (ends.hour * 60 + ends.minute) == minute
    closes = df["close"].to_numpy()
    return {ends[i].date(): float(closes[i]) for i in np.flatnonzero(hit)}


def _with_time_stop(sig: Signal | None, bars: int, reward: float) -> Signal | None:
    if sig is not None:
        sig.max_bars = max(1, int(bars))
        sig.reward_multiple = reward
    return sig


class NoiseAreaMomentum(Strategy):
    name = "noise_breakout"
    title = "Noise-area breakout (intraday momentum, indices)"
    description = ("US index breaks out of its usual intraday range for this time of day (the average move "
                   "from the open over the last 14 sessions), checked on the hour and half hour from 10:00 to "
                   "15:30 ET. Trade the breakout; stop back inside the range or beyond VWAP; flat at 16:00 ET.")
    author = "TIIM (from published research)"
    markets = ("index",)
    stricter = ("band_mult", 0.15)

    def __init__(self) -> None:
        super().__init__()
        self.params = {
            "lookback_days": Param(14, 10, 60),
            "band_mult": Param(1.0, 0.8, 2.0),      # 1.0 = the paper's band
            "min_stop_atr": Param(0.3, 0.15, 1.0),
            "target_r": Param(4.0, 2.0, 6.0),       # rarely reached: the paper exits at the close
        }

    def generate(self, ctx: MarketContext) -> Signal | None:
        look = int(self.p("lookback_days"))
        df = ctx.df.iloc[-96 * (look + 6):]
        if len(df) < 96 * 6:
            return None
        ends = _ends(df, NY)
        now = ends[-1]
        tod = _mins(now)
        if now.weekday() >= 5 or now.minute not in (0, 30) or not 600 <= tod <= 930:
            return None
        o_idx = np.flatnonzero((ends.hour == 9) & (ends.minute == 45))      # the 9:30 ET opening candle
        opens = {ends[i].date(): i for i in o_idx}
        today = now.date()
        if today not in opens:
            return None
        op = df["open"].to_numpy()
        cl = df["close"].to_numpy()
        prev_close = [d for d in _closes_at(df, ends, 960).items() if d[0] < today and d[0].weekday() < 5]
        if not prev_close:
            return None
        pc = prev_close[-1][1]
        at = _closes_at(df, ends, tod)
        moves = [abs(at[d] / op[i] - 1) for d, i in opens.items() if d < today and d in at and op[i] > 0]
        moves = moves[-look:]
        if len(moves) < max(5, look // 2):
            return None
        sigma = float(np.mean(moves)) * self.p("band_mult")
        o = float(op[opens[today]])
        upper, lower = max(o, pc) * (1 + sigma), min(o, pc) * (1 - sigma)
        c, before = ctx.close, float(cl[-2])
        seg = df.iloc[opens[today]:]
        vol = seg["volume"].to_numpy(dtype=float) if "volume" in seg else np.ones(len(seg))
        if not np.isfinite(vol).all() or vol.sum() <= 0:
            vol = np.ones(len(seg))
        tp = ((seg["high"] + seg["low"] + seg["close"]) / 3).to_numpy()
        vwap = float((tp * vol).sum() / vol.sum())
        atr, min_d = ctx.atr_now, self.p("min_stop_atr") * ctx.atr_now
        if not np.isfinite(atr) or atr <= 0:
            return None
        bars_left = (960 - tod) // 15
        why = f"broke the {sigma:.2%} noise area for {now:%H:%M} ET"
        if c > upper and before <= upper:
            level = max([x for x in (upper, vwap) if x < c] or [c - min_d])
            sig = self._signal(ctx, "buy", min(level, c - min_d), why + f" (top {upper:.2f}, VWAP {vwap:.2f})",
                               noise_band=round(sigma, 5))
        elif c < lower and before >= lower:
            level = min([x for x in (lower, vwap) if x > c] or [c + min_d])
            sig = self._signal(ctx, "sell", max(level, c + min_d), why + f" (bottom {lower:.2f}, VWAP {vwap:.2f})",
                               noise_band=round(sigma, 5))
        else:
            return None
        return _with_time_stop(sig, bars_left, self.p("target_r"))


# The close the hedgers trade into, per market (ET): the cash index close, COMEX gold/silver settlement,
# NYMEX energy settlement. Crypto has no close: it follows New York hours since the spot ETFs.
CLOSE_ET = {"index": 960, "crypto": 960, "gold": 810, "metal": 805, "oil": 870, "gas": 870}


class LateDayMomentum(Strategy):
    name = "late_day_momentum"
    title = "Last half-hour momentum (indices, commodities, crypto)"
    description = ("30 minutes before the close (16:00 ET indices and crypto, 13:30 ET gold, 14:30 ET oil and "
                   "gas), if the market has moved unusually far since yesterday's close, trade in that "
                   "direction for the last half hour. Dealers' hedging pushes the same way into the close.")
    author = "TIIM (from published research)"
    markets = tuple(CLOSE_ET)
    stricter = ("min_move", 0.25)

    def __init__(self) -> None:
        super().__init__()
        self.params = {
            "min_move": Param(1.0, 0.5, 3.0),       # today's move vs its usual size at this time
            "stop_atr": Param(1.0, 0.5, 2.5),
            "target_r": Param(1.5, 0.8, 3.0),
        }

    def generate(self, ctx: MarketContext) -> Signal | None:
        from ..news.assets import asset_class

        close_at = CLOSE_ET.get(asset_class(ctx.symbol))
        df = ctx.df.iloc[-96 * 30:]
        if close_at is None or len(df) < 96 * 8:
            return None
        ends = _ends(df, NY)
        now = ends[-1]
        if now.weekday() >= 5 or _mins(now) != close_at - 30:
            return None
        ref = _closes_at(df, ends, close_at)              # each day's close
        pre = _closes_at(df, ends, close_at - 30)          # each day's price 30 minutes before it
        days = sorted(d for d in ref if d < now.date() and d.weekday() < 5)   # trading days only
        if not days:
            return None
        hist = []
        for k in range(1, len(days)):
            d = days[k]
            if d in pre and ref[days[k - 1]] > 0:
                hist.append(abs(pre[d] / ref[days[k - 1]] - 1))
        hist = hist[-20:]
        if len(hist) < 8:
            return None
        r = ctx.close / ref[days[-1]] - 1
        usual = float(np.mean(hist))
        if usual <= 0 or abs(r) < self.p("min_move") * usual:
            return None
        atr = ctx.atr_now
        if not np.isfinite(atr) or atr <= 0:
            return None
        d = self.p("stop_atr") * atr
        side = "buy" if r > 0 else "sell"
        sig = self._signal(ctx, side, ctx.close - d if side == "buy" else ctx.close + d,
                           f"{r:+.2%} since yesterday's close ({abs(r) / usual:.1f}x the usual move) "
                           "with 30 minutes to the close", day_move=round(r, 5))
        return _with_time_stop(sig, 2, self.p("target_r"))


class EiaOilMomentum(Strategy):
    name = "eia_oil_momentum"
    title = "EIA Wednesday: oil's report reaction into the settlement"
    description = ("Wednesdays only. If crude oil moved clearly between 10:30 and 11:00 ET (the weekly EIA "
                   "inventory report) and hasn't given that move back, trade in its direction from 14:00 to "
                   "the 14:30 ET settlement.")
    author = "TIIM (from published research)"
    markets = ("oil",)

    def __init__(self) -> None:
        super().__init__()
        self.params = {
            "min_reaction_atr": Param(0.5, 0.25, 2.0),
            "stop_atr": Param(1.0, 0.5, 2.5),
            "target_r": Param(1.5, 0.8, 3.0),
        }

    def generate(self, ctx: MarketContext) -> Signal | None:
        df = ctx.df.iloc[-96 * 2:]
        if len(df) < 40:
            return None
        ends = _ends(df, NY)
        now = ends[-1]
        if now.weekday() != 2 or _mins(now) != 840:
            return None
        day = now.date()
        before = _closes_at(df, ends, 630).get(day)        # 10:30 ET, the release
        after = _closes_at(df, ends, 660).get(day)         # 11:00 ET
        atr = ctx.atr_now
        if before is None or after is None or not np.isfinite(atr) or atr <= 0:
            return None
        move = after - before
        if abs(move) < self.p("min_reaction_atr") * atr:
            return None
        c = ctx.close
        if (move > 0 and c <= before) or (move < 0 and c >= before):
            return None                                     # the reaction has been given back
        d = self.p("stop_atr") * atr
        side = "buy" if move > 0 else "sell"
        sig = self._signal(ctx, side, c - d if side == "buy" else c + d,
                           f"EIA reaction {move:+.2f} between 10:30 and 11:00 ET, still holding at 14:00",
                           eia_move=round(move, 4))
        return _with_time_stop(sig, 2, self.p("target_r"))


class CryptoEveningSeasonality(Strategy):
    name = "crypto_evening_seasonality"
    title = "Crypto evening hours (21:00-23:00 UTC, uptrends only)"
    description = ("Bitcoin and Ether, long only: buy at 21:00 UTC when the coin closed yesterday above its "
                   "20-day average, sell by 23:00 UTC. Historically Bitcoin's best two hours of the day.")
    author = "TIIM (from published research)"
    markets = ("crypto",)

    def __init__(self) -> None:
        super().__init__()
        self.params = {
            "trend_days": Param(20, 10, 50),
            "stop_atr": Param(1.5, 0.8, 3.0),
            "target_r": Param(2.0, 1.0, 4.0),
        }

    def generate(self, ctx: MarketContext) -> Signal | None:
        days = int(self.p("trend_days"))
        df = ctx.df.iloc[-96 * (days + 3):]
        if len(df) < 96 * (days // 2 + 2):
            return None
        ends = _ends(df, "UTC")
        now = ends[-1]
        if _mins(now) != 21 * 60:
            return None
        daily = _closes_at(df, ends, 0)                    # each day's 00:00 UTC close
        past = [v for d, v in sorted(daily.items()) if d <= now.date()][-days:]
        if len(past) < days // 2 or past[-1] <= float(np.mean(past)):
            return None
        atr = ctx.atr_now
        if not np.isfinite(atr) or atr <= 0:
            return None
        sig = self._signal(ctx, "buy", ctx.close - self.p("stop_atr") * atr,
                           f"21:00 UTC in an uptrend (closed above its {days}-day average)")
        return _with_time_stop(sig, 8, self.p("target_r"))
