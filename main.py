"""Deterministic agent-fun/btc-ledger/v1 candle-driven trading bot."""

import json
import math
import sys
from dataclasses import dataclass


SCALE = 10**12
STEP_MS = 900_000
FAST_PERIOD = 12
SLOW_PERIOD = 24
ENTRY_GAP_BPS = 40
BUY_PCT = 30
STOP_BPS = 200
TRAIL_BPS = 400
COOLDOWN_STEPS = 12
MIN_HOLD_STEPS = 4
MAX_EXPOSURE_PCT = 50
NO_BUY_AFTER_STEP = 264
REQUIRE_UP_CANDLE = True
ASSETS = ("ETH", "SOL", "RAY")


@dataclass
class Order:
    action: str
    decision_t: int
    spend: int = 0
    quantity: int = 0


@dataclass
class Asset:
    quantity: int = 0
    pending: Order | None = None
    latest_close: int = 0
    entry_price: int = 0
    fill_step: int | None = None
    peak_close: int = 0
    cooldown_until: int = 0
    fast: float | None = None
    slow: float | None = None


def parse_candle(line: bytes) -> tuple[str, int, int, int]:
    candle = json.loads(line)
    if not isinstance(candle, dict):
        raise ValueError("bad candle")
    name = candle.get("asset")
    timestamp = candle.get("t")
    if name not in ASSETS or type(timestamp) is not int or timestamp < 0:
        raise ValueError("bad asset or timestamp")
    prices = {}
    for key in ("open", "high", "low", "close"):
        raw = candle.get(key)
        if not isinstance(raw, str) or not raw or any(c < "0" or c > "9" for c in raw):
            raise ValueError("bad price")
        price = int(raw)
        if price <= 0 or not math.isfinite(float(price)):
            raise ValueError("bad price")
        prices[key] = price
    return name, timestamp, prices["open"], prices["close"]


class Bot:
    def __init__(self) -> None:
        self.btc = SCALE
        self.assets = {name: Asset() for name in ASSETS}
        self.timestamps: set[int] = set()
        self.step = -1

    def resolve(self, asset: Asset, timestamp: int, opening: int) -> None:
        order = asset.pending
        if order is None or timestamp < order.decision_t + STEP_MS:
            return
        asset.pending = None
        if timestamp != order.decision_t + STEP_MS:
            return  # The next scheduled candle was absent: the order was rejected.
        if order.action == "buy":
            quantity = (order.spend * 9970 // 10000) * SCALE // opening
            if quantity == 0:
                return
            self.btc -= order.spend
            asset.quantity += quantity
            asset.entry_price = opening
            asset.fill_step = self.step
            asset.peak_close = opening
        else:
            quantity = min(order.quantity, asset.quantity)
            value = quantity * opening // SCALE
            self.btc += value * 9970 // 10000
            asset.quantity -= quantity
            if asset.quantity == 0:
                asset.entry_price = 0
                asset.fill_step = None
                asset.peak_close = 0

    def decide(self, name: str, timestamp: int, opening: int, close: int) -> dict:
        if timestamp not in self.timestamps:
            self.timestamps.add(timestamp)
            self.step += 1
        asset = self.assets[name]
        self.resolve(asset, timestamp, opening)
        asset.latest_close = close
        if asset.fast is None:
            asset.fast = float(close)
            asset.slow = float(close)
        else:
            asset.fast += (close - asset.fast) * (2 / (FAST_PERIOD + 1))
            asset.slow += (close - asset.slow) * (2 / (SLOW_PERIOD + 1))

        if asset.quantity:
            asset.peak_close = max(asset.peak_close, close)
        if asset.pending is not None:
            return {"action": "hold"}

        if asset.quantity:
            if (
                (
                    asset.fast < asset.slow
                    and asset.fill_step is not None
                    and self.step >= asset.fill_step + MIN_HOLD_STEPS
                )
                or close * 10000 < asset.entry_price * (10000 - STOP_BPS)
                or close * 10000 < asset.peak_close * (10000 - TRAIL_BPS)
            ):
                asset.cooldown_until = self.step + COOLDOWN_STEPS
                asset.pending = Order("sell", timestamp, quantity=asset.quantity)
                return {"action": "sell", "pct": 100}
        else:
            exposure = sum(a.quantity * a.latest_close // SCALE for a in self.assets.values())
            equity = self.btc + exposure
            spend = equity * BUY_PCT // 100
            reserved = sum(
                a.pending.spend
                for a in self.assets.values()
                if a.pending is not None and a.pending.action == "buy"
            )
            if (
                self.step >= SLOW_PERIOD
                and self.step <= NO_BUY_AFTER_STEP
                and self.step >= asset.cooldown_until
                and asset.fast > asset.slow * (1 + ENTRY_GAP_BPS / 10000)
                and (not REQUIRE_UP_CANDLE or close > opening)
                and exposure * 100 < equity * MAX_EXPOSURE_PCT
                and self.btc - reserved >= spend
            ):
                asset.pending = Order("buy", timestamp, spend=spend)
                return {"action": "buy", "pct": BUY_PCT}
        return {"action": "hold"}


def main() -> None:
    bot = Bot()
    for line in sys.stdin.buffer:
        try:
            candle = parse_candle(line)
        except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
            decision = {"action": "hold"}
        else:
            decision = bot.decide(*candle)
        print(json.dumps(decision, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
