"""Copy trades that other traders post (forum, Telegram, Discord, Myfxbook...) - by pasting them in.

    t0m1e signal "XAUUSD BUY 2650 SL 2640 TP 2680" --source goldguy

Every source gets its own record ("copy_goldguy"). A posted trade goes through the same checks as the
agent's own setups (trend, weekly plan, group rules, news, gap rules, risk sizing) and, like every
strategy, is traded VIRTUALLY until that source's own results prove a positive edge (COPY_MIN_TRADES
results, positive average R, positive recent third). Posted entries that price has already left behind,
or that are older than COPY_MAX_AGE_HOURS, are dropped - copying late is how signal followers lose.
"""
from __future__ import annotations

import os
import re
import uuid

import pandas as pd

from .analysis.context import MarketContext
from .news.assets import INDICES, tradeable
from .strategies.base import Signal, Strategy

ALIASES = {
    "GOLD": "XAUUSD", "XAU": "XAUUSD", "SILVER": "XAGUSD", "XAG": "XAGUSD", "PLATINUM": "XPTUSD",
    "OIL": "XTIUSD", "USOIL": "XTIUSD", "WTI": "XTIUSD", "CRUDE": "XTIUSD", "BRENT": "XBRUSD", "UKOIL": "XBRUSD",
    "NATGAS": "XNGUSD", "GAS": "XNGUSD",
    "NAS100": "USTECH", "NAS": "USTECH", "NASDAQ": "USTECH", "NQ": "USTECH", "US100": "USTECH", "USTEC": "USTECH",
    "SPX": "US500", "SPX500": "US500", "SP500": "US500", "ES": "US500", "DOW": "US30", "DJI": "US30", "YM": "US30",
    "DJ30": "US30", "RUSSELL": "RUSS2000", "US2000": "RUSS2000", "DAX": "DE40", "GER40": "DE40", "FTSE": "UK100",
    "BTC": "BTCUSD", "BITCOIN": "BTCUSD", "XBT": "BTCUSD", "BTCUSDT": "BTCUSD",
    "ETH": "ETHUSD", "ETHEREUM": "ETHUSD", "ETHUSDT": "ETHUSD",
}
COMMODITY_PREFIX = ("XAU", "XAG", "XPT", "XPD", "XTI", "XBR", "XNG")
NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"


def _max_age() -> float:
    return float(os.getenv("COPY_MAX_AGE_HOURS") or 4)


def _num(s: str) -> float:
    """97,500 / 97,500.5 are thousands; 2650,5 (European) is a decimal comma."""
    if "," in s and ("." in s or re.fullmatch(r"\d{1,3}(,\d{3})+", s)):
        return float(s.replace(",", ""))
    return float(s.replace(",", "."))


def _symbol(words: list[str], explicit: str | None) -> str | None:
    if explicit:
        return ALIASES.get(explicit.upper(), explicit.upper())
    for w in words:
        if w.startswith("$") and len(w) > 1:
            return ALIASES.get(w[1:], w[1:])
    for w in words:
        if w in ALIASES:
            return ALIASES[w]
        if w in INDICES or (w.startswith(COMMODITY_PREFIX) and len(w) == 6) or w.startswith(("BTC", "ETH")):
            return w
    return None


def parse(text: str, symbol: str | None = None) -> dict:
    """One posted trade -> {symbol, side, entry, stop, target}. Raises ValueError with what's missing."""
    t = text.upper().replace("/", " ").replace("|", " ")
    words = re.findall(r"\$?[A-Z][A-Z0-9]*", t)
    sym = _symbol(words, symbol)
    side = ("buy" if re.search(r"\b(BUY|LONG|BULLISH|CALLS?)\b", t) else
            "sell" if re.search(r"\b(SELL|SHORT|BEARISH|PUTS?)\b", t) else None)
    stop = re.search(r"\b(?:SL|S\s?L|STOP(?:\s?LOSS)?|STOPLOSS)\b\s*[:=@]?\s*" + NUM, t)
    tp = re.search(r"\b(?:TP\s?1?|T\s?P\s?1?|TARGET\s?1?|TAKE\s?PROFIT\s?1?|TGT\s?1?)\b\s*[:=@]?\s*" + NUM, t)
    entry = re.search(r"(?:@|\bAT\b|\bENTRY\b|\bPRICE\b|\bE\b|\bOPEN\b)\s*[:=]?\s*" + NUM, t)
    if not entry:      # "XAUUSD BUY 2650 SL ..." : the first number after the side word
        m = re.search(r"\b(?:BUY|SELL|LONG|SHORT)\b(?:\s+(?:NOW|LIMIT|STOP|MARKET))?\s*[:@]?\s*" + NUM, t)
        entry = m
    missing = [n for n, v in (("market", sym), ("buy/sell", side), ("stop loss", stop)) if not v]
    if missing:
        raise ValueError("couldn't find the " + ", ".join(missing) + " in: " + text.strip()[:120])
    if not tradeable(sym):
        raise ValueError(f"{sym} isn't in the markets the agent trades (stocks, indices, commodities, BTC, ETH)")
    out = {"symbol": sym, "side": side, "stop": _num(stop.group(1)),
           "entry": _num(entry.group(1)) if entry else None, "target": _num(tp.group(1)) if tp else None}
    ref = out["entry"]
    if ref is not None:
        if (side == "buy" and out["stop"] >= ref) or (side == "sell" and out["stop"] <= ref):
            raise ValueError(f"the stop {out['stop']} is on the wrong side of the entry {ref} for a {side}")
        if out["target"] is not None and (out["target"] - ref) * (1 if side == "buy" else -1) <= 0:
            raise ValueError(f"the target {out['target']} is on the wrong side of the entry {ref}")
    return out


def source_name(source: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_")[:24]
    if not clean:
        raise ValueError("give the source a name, e.g. --source goldguy")
    return "copy_" + clean


def add(journal, text: str, source: str, symbol: str | None = None, now: pd.Timestamp | None = None) -> dict:
    sig = parse(text, symbol)
    sig.update({"id": uuid.uuid4().hex[:8], "strategy": source_name(source), "text": text.strip()[:300],
                "received_at": (now or pd.Timestamp.now(tz="UTC")).isoformat(), "status": "pending"})
    journal.set(f"inbox:{sig['id']}", sig)
    return sig


def pending(journal) -> list[dict]:
    return [v for v in journal.values_with_prefix("inbox:") if v.get("status") == "pending"]


def everything(journal) -> list[dict]:
    return sorted(journal.values_with_prefix("inbox:"), key=lambda v: v["received_at"])


class CopySource(Strategy):
    """The posted trades of one source, as a strategy the agent can judge like any other."""

    title = "Copied trades"
    author = "pasted in"
    markets = ("index", "stock", "gold", "metal", "oil", "gas", "crypto")

    def __init__(self, name: str = "copy_source", journal=None) -> None:
        super().__init__()
        self.name = name
        self.title = f"Copied: {name[5:]}"
        self.description = f"Trades posted by {name[5:]}, pasted in with `signal --source {name[5:]}`."
        self.journal = journal

    def clone(self, name: str | None = None) -> "CopySource":
        return CopySource(name or self.name, self.journal)

    def generate(self, ctx: MarketContext) -> Signal | None:
        if self.journal is None:
            return None
        for item in pending(self.journal):
            if item["strategy"] != self.name or item["symbol"] != ctx.symbol:
                continue
            # the newest closed candle can start up to ~30 min before "now"; never judge a post on older candles
            if ctx.time + pd.Timedelta(minutes=30) < pd.Timestamp(item["received_at"]):
                continue
            sig, why = self._judge(item, ctx)
            item["status"] = "used" if sig else "dropped"
            item["outcome"] = why
            item["handled_at"] = ctx.time.isoformat()
            self.journal.set(f"inbox:{item['id']}", item)
            if sig:
                return sig
        return None

    def _judge(self, item: dict, ctx: MarketContext) -> tuple[Signal | None, str]:
        age = (ctx.time - pd.Timestamp(item["received_at"])).total_seconds() / 3600
        if age > _max_age():
            return None, f"too old ({age:.1f}h) by the time the market was checked"
        c, side, stop, tgt = ctx.close, item["side"], item["stop"], item["target"]
        d = 1 if side == "buy" else -1
        if (c - stop) * d <= 0:
            return None, f"price {c:.5g} is already past the stop {stop:.5g}"
        if tgt is not None and (tgt - c) * d <= 0:
            return None, f"price {c:.5g} already reached the target {tgt:.5g}"
        ref = item["entry"]
        if ref is not None:
            planned = abs(ref - stop)
            if (c - ref) * d > 0.35 * planned:
                return None, f"price {c:.5g} has run {abs(c - ref) / planned:.0%} of the stop distance past the posted entry - too late"
        sig = self._signal(ctx, side, stop, f"{self.name[5:]} posted: {item['text'][:120]}", copy_source=self.name[5:])
        if sig is None:
            return None, "the stop is on the wrong side of the current price"
        if tgt is not None:
            sig.reward_multiple = round(min(6.0, max(0.5, abs(tgt - c) / (abs(c - stop) or 1e-12))), 2)
        return sig, "taken to the agent's checks"


def strategies(journal) -> list[CopySource]:
    """One CopySource for every source that has trades waiting."""
    return [CopySource(n, journal) for n in sorted({i["strategy"] for i in pending(journal)})]
