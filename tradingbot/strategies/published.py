"""Two strategies taken from published research. They are NOT assumed to work on this account: like every
strategy they trade virtually until their own results show a positive edge (proven-only mode).

trend_momentum - time-series momentum (Moskowitz, Ooi & Pedersen 2012; Hurst, Ooi & Pedersen 2017): markets
    that have been rising keep rising, and falling markets keep falling, over about 1 to 12 months, across
    equity indices, commodities and more. Here: the Monthly, Weekly and Daily trends must all agree; entry
    is a 15m break of the last 4 hours' range in that direction, not stretched and not after a long streak.

stocks_in_play_orb - opening range breakout on "stocks in play" (Zarattini, Barbon & Aziz 2024): US stocks
    trading on unusually heavy volume at the open tend to continue in the direction of the opening candle.
    Here: first 15m candle after the 9:30 ET open (volume at least 1.5x its usual size), enter when a later
    candle closes beyond it in the same direction, stop at the other end of the opening candle.
    (A replication on index CFDs found the edge disappeared after costs, so this is stocks only.)
"""
from __future__ import annotations

import pandas as pd

from ..analysis.context import MarketContext
from .base import Param, Signal, Strategy


class TrendMomentum(Strategy):
    name = "trend_momentum"
    title = "Time-series momentum (Monthly + Weekly + Daily agree)"
    description = ("Published trend-following: trade only in the direction all of Monthly, Weekly and Daily "
                   "trends agree on, entering on a 15m break of the last 4 hours' range, never after an "
                   "extended run. Stop 2x the 4H ATR; target 2.5R.")
    author = "TIIM (from published research)"
    markets = ("index", "gold", "metal", "oil", "gas", "crypto", "stock")
    stricter = ("max_stretch", -0.2)

    def __init__(self) -> None:
        super().__init__()
        self.params = {
            "lookback_bars": Param(16, 8, 48),     # 15m candles: 16 = 4 hours
            "stop_atr_4h": Param(2.0, 1.0, 3.5),
            "max_stretch": Param(1.8, 0.8, 3.0),   # daily candle distance from its average, in ATRs
        }

    def generate(self, ctx: MarketContext) -> Signal | None:
        f = ctx.htf
        if not all(k in f for k in ("1M", "1W", "1D", "4H")) or len(ctx.df) < 60:
            return None
        d = f["1M"].direction
        if d == 0 or f["1W"].direction != d or f["1D"].direction != d:
            return None
        h4, day = f["4H"], f["1D"]
        if (day.stretch_atr * d) > self.p("max_stretch") or abs(day.streak) >= 6 and day.streak * d > 0:
            return None
        if (h4.ema_side == "above") != (d > 0) and h4.ema_side:
            return None
        n = int(self.p("lookback_bars"))
        prior = ctx.df.iloc[-n - 1:-1]
        c = ctx.close
        if d > 0 and c > float(prior["high"].max()):
            side, stop = "buy", c - self.p("stop_atr_4h") * (h4.atr or ctx.atr_now * 4)
        elif d < 0 and c < float(prior["low"].min()):
            side, stop = "sell", c + self.p("stop_atr_4h") * (h4.atr or ctx.atr_now * 4)
        else:
            return None
        sig = self._signal(ctx, side, stop, f"Monthly, Weekly and Daily all {'up' if d > 0 else 'down'}; "
                           f"15m broke the last {n} candles' range", momentum_dir=d)
        if sig is not None:
            sig.reward_multiple = 2.5
        return sig


class StocksInPlayORB(Strategy):
    name = "stocks_in_play_orb"
    title = "Opening range breakout on stocks in play"
    description = ("US stock with heavy volume in its first 15m candle after the open: enter when a later "
                   "candle closes beyond that candle in its direction; stop at the opposite end of it; "
                   "closed before the end of the day by the gap rules.")
    author = "TIIM (from published research)"
    markets = ("stock",)

    def __init__(self) -> None:
        super().__init__()
        self.params = {"min_rel_volume": Param(1.5, 1.0, 4.0), "target_r": Param(2.0, 1.0, 4.0)}

    def generate(self, ctx: MarketContext) -> Signal | None:
        df = ctx.df
        if len(df) < 200 or "volume" not in df:
            return None
        ny = df.index.tz_convert("America/New_York") if df.index.tz is not None else df.index.tz_localize("UTC").tz_convert("America/New_York")
        day = ny[-1].date()
        today = [i for i, t in enumerate(ny) if t.date() == day]
        if len(today) < 2:
            return None
        first = today[0]
        if not (ny[first].hour == 9 and ny[first].minute == 30):
            return None                                   # the open candle isn't in the data (late start/holiday)
        if ny[-1].hour >= 14:                              # the move has had its chance; no late entries
            return None
        o = df.iloc[first]
        # relative volume: this open candle against the open candle of the previous 10 sessions
        past = [i for i, t in enumerate(ny) if t.hour == 9 and t.minute == 30 and t.date() != day][-10:]
        vols = [float(df["volume"].iloc[i]) for i in past if float(df["volume"].iloc[i]) > 0]
        if len(vols) < 5 or float(o["volume"]) < self.p("min_rel_volume") * (sum(vols) / len(vols)):
            return None
        direction = 1 if o["close"] > o["open"] else -1 if o["close"] < o["open"] else 0
        if direction == 0:
            return None
        c = ctx.close
        later = df.iloc[first + 1:-1]
        if len(later) and ((later["close"] > o["high"]).any() if direction > 0 else (later["close"] < o["low"]).any()):
            return None                                   # already broke out earlier: that entry is gone
        if direction > 0 and c > float(o["high"]):
            side, stop = "buy", float(o["low"])
        elif direction < 0 and c < float(o["low"]):
            side, stop = "sell", float(o["high"])
        else:
            return None
        sig = self._signal(ctx, side, stop, f"opening 15m candle on {float(o['volume']) / (sum(vols) / len(vols)):.1f}x "
                           f"usual volume; broke out {'up' if direction > 0 else 'down'}", orb=True)
        if sig is not None:
            sig.reward_multiple = self.p("target_r")
        return sig
