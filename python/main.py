"""Bonney Perp Carry: a small, steady crypto-perpetuals paper bot.

The race is scored by MPPM with gamma 10, so variance is expensive and a
liquidation is fatal. This bot therefore trades tiny slices only: at most
6% of equity per symbol and 18% gross across BTC, ETH and SOL perpetuals.
Direction comes from a slow trend read (fast average versus slow average
plus twelve-bar momentum). Positions are rebalanced only when the target
moves by at least 0.8% of equity, which keeps order count and fees low
while still producing regular fills over a seven-day window.

Prices are Kraken public spot mids (predicted.gg serves no quotes, and
the perpetuals track spot closely enough for a trend read).
Orders go to predicted.gg with asset_class "crypto", perpetual symbols
only, tagged mf1.<commit8>.<n>. No spot order is ever sent.

Environment: CT_API_KEY and RACE_COMMIT8 are required for live trading.
DRY_RUN=1 prints intended orders without sending them. ONCE=1 runs a
single cycle. POLL_INTERVAL_SEC defaults to 240.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SYMBOLS = ["BTC-PERP.HYPERLIQUID", "ETH-PERP.HYPERLIQUID", "SOL-PERP.HYPERLIQUID"]
MAX_PER_SYMBOL = 0.06
REBALANCE_BAND = 0.008
STATE_PATH = Path(os.environ.get("BOT_STATE", "perp-carry-state.json"))
UA = "bonney-perp-carry/1.0"


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_json(url: str, payload=None, api_key: str = ""):
    # requests when available: urllib reads some predicted.gg pages
    # truncated on this network, requests does not. Stdlib fallback
    # keeps the bot runnable anywhere.
    headers = {"Accept": "application/json", "User-Agent": UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            try:
                import requests

                if payload is None:
                    resp = requests.get(url, headers=headers, timeout=30)
                else:
                    resp = requests.post(url, json=payload, headers=headers, timeout=30)
                if resp.status_code >= 400:
                    raise RuntimeError(f"HTTP {resp.status_code} {url}: {resp.text[:300]}")
                return resp.json()
            except ImportError:
                data = json.dumps(payload).encode() if payload is not None else None
                if data is not None:
                    headers["Content-Type"] = "application/json"
                req = Request(url, data=data, headers=headers, method="POST" if data else "GET")
                with urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode())
        except HTTPError as err:
            raise RuntimeError(f"HTTP {err.code} {url}: {err.read().decode(errors='replace')[:300]}") from err
        except RuntimeError:
            raise
        except Exception as err:  # dropped or truncated connections happen
            last_error = err
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"request failed after retries: {url}: {last_error}")


KRAKEN_PAIRS = {
    "BTC-PERP.HYPERLIQUID": "XXBTZUSD",
    "ETH-PERP.HYPERLIQUID": "XETHZUSD",
    "SOL-PERP.HYPERLIQUID": "SOLUSD",
}


def kraken_mids() -> dict[str, float]:
    doc = http_json("https://api.kraken.com/0/public/Ticker?pair=XBTUSD,ETHUSD,SOLUSD")
    result = doc.get("result") or {}
    out = {}
    for symbol, pair in KRAKEN_PAIRS.items():
        tick = result.get(pair) or {}
        try:
            price = (float(tick["a"][0]) + float(tick["b"][0])) / 2.0
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if math.isfinite(price) and price > 0:
            out[symbol] = price
    return out


def trend_target(prices: list[float], equity: float) -> float:
    """Signed target notional for one symbol; zero until twelve bars exist."""
    if len(prices) < 12:
        return 0.0
    fast = sum(prices[-4:]) / 4.0
    slow = sum(prices[-12:]) / 12.0
    momentum = prices[-1] / prices[-12] - 1.0
    drift = (fast - slow) / slow
    score = drift * 2.0 + momentum
    if score > 0.006:
        frac = MAX_PER_SYMBOL
    elif score > 0.0015:
        frac = MAX_PER_SYMBOL / 2.0
    elif score < -0.006:
        frac = -MAX_PER_SYMBOL / 2.0  # shorts stay half size: funding and squeezes bite
    elif score < -0.0015:
        frac = -MAX_PER_SYMBOL / 4.0
    else:
        frac = 0.0
    return equity * frac


class Carry:
    def __init__(self) -> None:
        self.api_key = os.environ.get("CT_API_KEY", "").strip()
        self.commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
        self.dry = os.environ.get("DRY_RUN", "1") != "0"
        self.history: dict[str, deque[float]] = {s: deque(maxlen=48) for s in SYMBOLS}
        self.seq = int(time.time())
        self.peak = 0.0
        if STATE_PATH.exists():
            try:
                saved = json.loads(STATE_PATH.read_text())
                self.peak = float(saved.get("peak_equity") or 0.0)
                self.seq = max(self.seq, int(saved.get("seq") or 0))
                for sym, bars in (saved.get("history") or {}).items():
                    if sym in self.history:
                        self.history[sym].extend(float(x) for x in bars[-48:])
            except (ValueError, TypeError):
                pass

    def save(self) -> None:
        STATE_PATH.write_text(json.dumps({
            "peak_equity": self.peak,
            "seq": self.seq,
            "history": {s: list(h) for s, h in self.history.items()},
        }))

    def order(self, symbol: str, side: str, notional: float) -> None:
        self.seq += 1
        tag = f"mf1.{self.commit8}.{self.seq}"
        body = {
            "client_order_id": tag,
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "notional": f"{abs(notional):.2f}",
            "time_in_force": "gtc",
        }
        if self.dry:
            print(f"[{stamp()}] DRY {side} ${abs(notional):.2f} {symbol} id={tag}", flush=True)
            return
        accepted = http_json(f"{API}/v1/orders", body, self.api_key)
        order = accepted.get("order") or {}
        print(f"[{stamp()}] {side} ${abs(notional):.2f} {symbol} id={tag} status={order.get('status')}", flush=True)

    def cycle(self) -> None:
        account = http_json(f"{API}/v1/account", api_key=self.api_key)
        equity = float(account.get("equity") or 0.0)
        if equity <= 0:
            raise RuntimeError("equity unavailable")
        self.peak = max(self.peak, equity)
        # Drawdown brake: past 3% from peak, halve every target; past 6%, go flat.
        drawdown = 1.0 - equity / self.peak if self.peak else 0.0
        brake = 0.0 if drawdown > 0.06 else 0.5 if drawdown > 0.03 else 1.0

        positions = {}
        for item in http_json(f"{API}/v1/positions", api_key=self.api_key).get("items", []):
            positions[str(item["symbol"])] = float(item.get("qty") or 0.0)

        prices = kraken_mids()
        for symbol in SYMBOLS:
            price = prices.get(symbol)
            if not price:
                continue
            bars = self.history[symbol]
            if bars and abs(price / bars[-1] - 1.0) > 0.05:
                # A five-percent jump in one poll is a bad tick or a crash;
                # either way, do not chase it this cycle.
                print(f"[{stamp()}] {symbol} jump guard: {bars[-1]:.4f} -> {price:.4f}", flush=True)
                bars.append(price)
                continue
            bars.append(price)
            target = trend_target(list(bars), equity) * brake
            current = positions.get(symbol, 0.0) * price
            delta = target - current
            print(f"[{stamp()}] {symbol} px={price:.4f} bars={len(self.history[symbol])} "
                  f"target=${target:.2f} current=${current:.2f} equity=${equity:.2f}", flush=True)
            if abs(delta) < equity * REBALANCE_BAND:
                continue
            try:
                self.order(symbol, "buy" if delta > 0 else "sell", delta)
            except RuntimeError as err:
                print(f"[{stamp()}] {symbol} order refused: {err}", file=sys.stderr, flush=True)
        self.save()


def main() -> int:
    bot = Carry()
    if not bot.dry and not bot.api_key:
        print("CT_API_KEY is required when DRY_RUN=0", file=sys.stderr)
        return 1
    if not re.fullmatch(r"[0-9a-f]{8}", bot.commit8):
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit", file=sys.stderr)
        return 1
    poll = max(30, int(os.environ.get("POLL_INTERVAL_SEC", "240")))
    print(f"[{stamp()}] Bonney Perp Carry live={not bot.dry} commit8={bot.commit8} poll={poll}s", flush=True)
    while True:
        try:
            bot.cycle()
        except Exception as err:  # keep the week-long race alive through blips
            print(f"[{stamp()}] cycle error: {err}", file=sys.stderr, flush=True)
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
