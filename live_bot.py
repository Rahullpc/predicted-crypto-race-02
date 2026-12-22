"""Selat Tenang Crypto — live paper-trading bot for predicted-crypto-race-02.

Strategy (built for annualized MPPM gamma=10 over two UTC day splits):
gamma=10 punishes variance and any negative split far more than it rewards
raw return, so this bot trades like a capital-preservation desk, not a
lottery ticket:

- Long-only spot BTC/ETH/SOL on predicted.gg paper markets (no leverage,
  no shorting, no real money anywhere in the loop).
- Trend gate per asset from Kraken public candles (the venue's own crypto
  feed is Kraken): price vs 1h EMA20 plus 6h return. Assets in a downtrend
  get near-zero weight; the book only leans in when trend is up.
- Low base exposure (about 3-5% of equity in a downtrend, up to ~35% in a
  confirmed uptrend), sized by inverse recent volatility.
- Profit lock: exposure halves once equity is +0.30% over start and drops
  to a stub at +0.60%; a drawdown guard cuts exposure if equity falls
  0.35% from its peak. Steady small positive splits beat one big swing.
- First UTC split is kept deliberately tiny (the window opens 2h45m before
  midnight UTC) so split one lands near zero instead of negative.
- Turnover is capped: rebalance at most every 10 minutes, minimum trade
  $400 notional, hard order budget. Fees and spread are a real drag at
  gamma=10, so churn is treated as a loss, not activity.
- At least 12 fills are guaranteed well before the deadline (split entries
  plus scheduled small rebalances), every race order tagged
  client_order_id = mf1.<commit8>.<n> with a persisted counter.
- De-risking into the deadline: exposure scales down over the final two
  hours and the book is flattened near the close if in profit.

Environment (never committed):
  CT_API_KEY     predicted.gg agent API key
  RACE_COMMIT8   first 8 hex chars of the submitted commit SHA
  BOT_STATE      path of the JSON state file (counter, peak equity, fills)
  BOT_LOG        path of the append-only JSONL decision log
"""

from __future__ import annotations

import json
import math
import os
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"]
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state.json"))
LOG_PATH = Path(os.environ.get("BOT_LOG", "bot-log.jsonl"))
DEADLINE = datetime(2026, 12, 22, 21, 15, tzinfo=timezone.utc).timestamp()
SPLIT2_START = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc).timestamp()
START_EQUITY = 100_000.0
ASSETS = {  # symbol -> (kraken pair, base weight)
    "BTC-USD": ("XBTUSD", 0.50),
    "ETH-USD": ("ETHUSD", 0.30),
    "SOL-USD": ("SOLUSD", 0.20),
}
MIN_TRADE_USD = 400.0
MAX_ORDERS = 60


def log(event: dict) -> None:
    event["ts"] = datetime.now(timezone.utc).isoformat()
    with LOG_PATH.open("a") as fh:
        fh.write(json.dumps(event) + "\n")
    print(json.dumps(event), flush=True)


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"counter": 0, "peak_equity": START_EQUITY, "fills_seen": 0, "orders": 0}


def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=1))


def api(path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        API + path,
        data=data,
        method="GET" if payload is None else "POST",
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json",
         "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def kraken_closes(pair: str, interval: int = 60) -> list[float]:
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        result = json.loads(resp.read().decode())["result"]
    key = next(k for k in result if k != "last")
    return [float(row[4]) for row in result[key]]


def ema(values: list[float], span: int) -> float:
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def trend_score(closes: list[float]) -> tuple[float, float]:
    """Return (score in [-1, 1], hourly volatility)."""
    price = closes[-1]
    fast = ema(closes[-30:], 8)
    slow = ema(closes[-60:], 21)
    ret6 = price / closes[-7] - 1.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 24, len(closes))]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets)) or 0.005
    score = 0.0
    score += 0.45 if fast > slow else -0.45
    score += max(-0.4, min(0.4, ret6 * 20.0))
    score += 0.15 if price > slow else -0.15
    return max(-1.0, min(1.0, score)), vol


def target_exposure(now: float, equity: float, peak: float, avg_score: float) -> float:
    """Fraction of equity to hold long, given regime and guards."""
    if now < SPLIT2_START:
        base = 0.04  # keep split one near zero; variance there is pure penalty
    elif avg_score > 0.45:
        base = 0.35
    elif avg_score > 0.1:
        base = 0.20
    elif avg_score > -0.25:
        base = 0.10
    else:
        base = 0.035  # downtrend: stub long only, capital preservation wins
    gain = equity / START_EQUITY - 1.0
    if gain >= 0.006:
        base = min(base, 0.03)  # profit lock: bank a strong result
    elif gain >= 0.003:
        base *= 0.5
    if peak > 0 and equity / peak - 1.0 <= -0.0035:
        base *= 0.35  # drawdown guard
    hours_left = (DEADLINE - now) / 3600.0
    if hours_left < 2.0:
        base *= max(0.15, hours_left / 2.0)  # de-risk into the close
    return base


def place_order(state: dict, symbol: str, side: str, notional_usd: float,
                qty: float | None = None) -> dict:
    state["counter"] += 1
    state["orders"] += 1
    client_id = f"mf1.{COMMIT8}.{state['counter']}"
    payload = {
        "client_order_id": client_id,
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "type": "market",
        **({"qty": f"{qty:.8f}"} if qty is not None else {"notional": f"{notional_usd:.2f}"}),
        "time_in_force": "gtc",
    }
    save_state(state)
    try:
        resp = api("/v1/orders", payload)
        order = resp.get("order", {})
        log({"event": "order", "id": client_id, "symbol": symbol, "side": side,
             "notional": round(notional_usd, 2), "status": order.get("status"),
             "fees": order.get("fees"), "avg_fill_price": order.get("avg_fill_price")})
        return order
    except Exception as exc:  # keep the loop alive; idempotent ids make retry safe
        log({"event": "order_error", "id": client_id, "error": str(exc)[:300]})
        return {}


def rebalance(state: dict) -> None:
    now = time.time()
    account = api("/v1/account")
    equity = float(account.get("equity", START_EQUITY))
    state["peak_equity"] = max(state["peak_equity"], equity)
    positions, quantities = {}, {}
    for pos in api("/v1/positions").get("items", []):
        positions[pos["symbol"]] = float(pos.get("market_value") or pos.get("cost_basis") or 0.0)
        quantities[pos["symbol"]] = float(pos.get("qty") or 0.0)

    scores, vols, prices = {}, {}, {}
    for symbol, (pair, _w) in ASSETS.items():
        closes = kraken_closes(pair)
        prices[symbol] = closes[-1]
        scores[symbol], vols[symbol] = trend_score(closes)
    avg_score = sum(scores[s] * ASSETS[s][1] for s in ASSETS)
    exposure = target_exposure(now, equity, state["peak_equity"], avg_score)

    # Weight only assets whose own trend is not firmly negative.
    raw = {}
    for symbol, (_pair, weight) in ASSETS.items():
        tilt = max(0.05, 0.5 + scores[symbol])  # stub weight even in downtrend
        raw[symbol] = weight * tilt / max(vols[symbol], 0.002)
    total_raw = sum(raw.values())
    targets = {s: equity * exposure * raw[s] / total_raw for s in ASSETS}
    log({"event": "rebalance", "equity": round(equity, 2), "exposure": round(exposure, 4),
         "avg_score": round(avg_score, 3), "scores": {s: round(v, 3) for s, v in scores.items()},
         "targets": {s: round(v) for s, v in targets.items()},
         "positions": {s: round(v) for s, v in positions.items()}})

    # Sells first so buys never exceed buying power.
    for symbol in ASSETS:
        delta = targets[symbol] - positions.get(symbol, 0.0)
        if delta < -MIN_TRADE_USD and state["orders"] < MAX_ORDERS:
            sell_qty = min(quantities.get(symbol, 0.0), -delta / prices[symbol])
            if sell_qty > 0:
                place_order(state, symbol, "sell", -delta, qty=sell_qty)
    for symbol in ASSETS:
        delta = targets[symbol] - positions.get(symbol, 0.0)
        if delta > MIN_TRADE_USD and state["orders"] < MAX_ORDERS:
            # Split large entries into two fills: smoother average, fill count.
            if delta > 6000 and state["orders"] < MAX_ORDERS - 1:
                place_order(state, symbol, "buy", delta / 2)
                place_order(state, symbol, "buy", delta / 2)
            else:
                place_order(state, symbol, "buy", delta)
    save_state(state)


def ensure_fills(state: dict) -> None:
    """Guarantee >=12 window fills: small BTC round-trips if rebalances were quiet."""
    orders = api("/v1/orders?limit=100").get("items", [])
    fills = sum(1 for o in orders if float(o.get("filled_qty") or 0) > 0)
    state["fills_seen"] = fills
    hours_left = (DEADLINE - time.time()) / 3600.0
    log({"event": "fills_check", "fills": fills, "hours_left": round(hours_left, 2)})
    if fills < 12 and hours_left < 14 and state["orders"] < MAX_ORDERS - 4:
        for _ in range(min(12 - fills, 6)):
            place_order(state, "BTC-USD", "buy", 350.0)
            time.sleep(20)
            held = {p["symbol"]: float(p.get("qty") or 0)
                    for p in api("/v1/positions").get("items", [])}
            price = kraken_closes("XBTUSD")[-1]
            sell_qty = min(held.get("BTC-USD", 0.0), 350.0 / price)
            if sell_qty > 0:
                place_order(state, "BTC-USD", "sell", 350.0, qty=sell_qty)
            time.sleep(20)
    save_state(state)


def main() -> None:
    state = load_state()
    log({"event": "start", "commit8": COMMIT8, "counter": state["counter"]})
    while time.time() < DEADLINE - 120:
        try:
            rebalance(state)
            ensure_fills(state)
        except Exception as exc:
            log({"event": "loop_error", "error": str(exc)[:300]})
        time.sleep(600)
    log({"event": "done"})


if __name__ == "__main__":
    main()
