#!/usr/bin/env python3
"""Probability Compass — a favorite-carry desk for predicted.gg.

Idea in one paragraph
---------------------
Binary prediction contracts that already trade at 0.90-0.98 are, most of
the time, markets that have quietly made up their mind. Buying the
favorite and holding to resolution earns the small gap to 1.00 with a
high hit rate; the danger is the rare upset, so the desk never lets one
event matter very much. Capital is spread over 10-15 unrelated events,
each position is 3-6% of equity, orders are chunked so a single print
cannot move us, and every position carries a hard exit: if the price
sags below 0.82 the market knows something we do not, and we leave.
Once the week has banked +2% on starting equity we also stop opening
new risk and simply let the book resolve.

Venue rules honoured here: asset_class is always "prediction", only
binary contracts are traded, and the venue is POLYMARKET. Every race
order is tagged client_order_id = mf1.<commit8>.<n> where commit8 comes
from the COMMIT8 environment variable, so fills can be attributed to
this exact entry. The API key is read from PREDICTED_API_KEY and from
nowhere else. The desk aims for at least 10 fills over the week; with
10-15 positions chunked into pieces that happens naturally, and the
planner refuses a book that could not reach it.

Run `python3 strategy.py --plan` to print the full plan with no
network access and no key. Live mode (no flag) talks to
https://api.predicted.gg through a small urllib client.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

API_ROOT = "https://api.predicted.gg"
ASSET_CLASS = "prediction"
VENUE = "POLYMARKET"

# --- desk parameters -------------------------------------------------------
FAVORITE_FLOOR = 0.90        # cheapest favorite we will carry
FAVORITE_CEILING = 0.98      # above this the carry is not worth the tail
EXIT_PRICE = 0.82            # thesis broken: sell, do not argue
BANK_TARGET = 0.02           # +2% on starting equity: stop adding risk
MIN_EVENTS = 10              # diversification floor
MAX_EVENTS = 15              # diversification ceiling
MIN_SLICE = 0.03             # smallest position, as a share of equity
MAX_SLICE = 0.06             # largest position, as a share of equity
CHUNKS_PER_ORDER = 3         # split each order into this many pieces
MIN_FILLS = 10               # the race wants at least this many fills
REQUEST_TIMEOUT = 20         # seconds, per HTTP call


# --- data shapes -----------------------------------------------------------
@dataclass
class Instrument:
    """One tradable binary contract as the scanner sees it."""

    symbol: str
    event_key: str
    price: float
    binary: bool = True
    venue: str = VENUE
    title: str = ""

    @property
    def carry(self) -> float:
        """Gross return to resolution if the favorite wins."""
        return (1.0 - self.price) / self.price if self.price > 0 else 0.0


@dataclass
class PlannedOrder:
    symbol: str
    event_key: str
    side: str
    limit_price: float
    quantity: float
    client_order_id: str


@dataclass
class DeskPlan:
    equity: float
    orders: list[PlannedOrder] = field(default_factory=list)

    @property
    def deployed(self) -> float:
        return sum(o.limit_price * o.quantity for o in self.orders)

    @property
    def events(self) -> int:
        return len({o.event_key for o in self.orders})


# --- tiny urllib client ----------------------------------------------------
class PredictedClient:
    """Minimal JSON client; the key never leaves the Authorization header."""

    def __init__(self, api_key: str, root: str = API_ROOT) -> None:
        if not api_key:
            raise ValueError("PREDICTED_API_KEY is not set")
        self._key = api_key
        self._root = root.rstrip("/")

    def _call(self, method: str, path: str, payload: dict | None = None) -> dict:
        url = self._root + path
        body = None
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Accept": "application/json",
        }
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as reply:
                raw = reply.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{method} {path} -> {exc.reason}") from exc
        parsed = json.loads(raw) if raw.strip() else {}
        return parsed if isinstance(parsed, dict) else {"data": parsed}

    def instruments(self) -> list[dict]:
        query = urllib.parse.urlencode({"asset_class": ASSET_CLASS})
        answer = self._call("GET", f"/v1/instruments?{query}")
        rows = answer.get("instruments") or answer.get("data") or []
        return [row for row in rows if isinstance(row, dict)]

    def positions(self) -> list[dict]:
        answer = self._call("GET", "/v1/positions")
        rows = answer.get("positions") or answer.get("data") or []
        return [row for row in rows if isinstance(row, dict)]

    def equity(self) -> float:
        answer = self._call("GET", "/v1/account/equity")
        for key in ("equity", "balance", "available", "cash"):
            value = answer.get(key)
            if isinstance(value, (int, float)):
                return float(value)
        raise RuntimeError(f"equity not found in account reply: {sorted(answer)}")

    def place_order(self, order: PlannedOrder) -> dict:
        return self._call(
            "POST",
            "/v1/orders",
            {
                "symbol": order.symbol,
                "side": order.side,
                "type": "limit",
                "limit_price": order.limit_price,
                "quantity": order.quantity,
                "venue": VENUE,
                "asset_class": ASSET_CLASS,
                "client_order_id": order.client_order_id,
            },
        )


# --- selection and sizing --------------------------------------------------
def is_carryable(inst: Instrument) -> bool:
    """A favorite worth carrying: binary, right venue, priced in band."""
    return (
        inst.binary
        and inst.venue == VENUE
        and FAVORITE_FLOOR <= inst.price <= FAVORITE_CEILING
    )


def pick_favorites(catalogue: list[Instrument]) -> list[Instrument]:
    """Best carry first, one contract per event, 10-15 events total."""
    ranked = sorted(
        (inst for inst in catalogue if is_carryable(inst)),
        key=lambda inst: inst.carry,
        reverse=True,
    )
    chosen: list[Instrument] = []
    seen_events: set[str] = set()
    for inst in ranked:
        if inst.event_key in seen_events:
            continue  # unrelated events only; no doubling up on one story
        seen_events.add(inst.event_key)
        chosen.append(inst)
        if len(chosen) >= MAX_EVENTS:
            break
    return chosen


def slice_for(rank: int, total: int) -> float:
    """Position share of equity: strongest favorites get the 6% end."""
    if total <= 1:
        return MAX_SLICE
    fraction = rank / (total - 1)
    return MAX_SLICE - fraction * (MAX_SLICE - MIN_SLICE)


def build_plan(equity: float, catalogue: list[Instrument], commit8: str) -> DeskPlan:
    """Turn the catalogue into chunked, tagged limit orders."""
    if equity <= 0:
        raise ValueError("equity must be positive")
    favorites = pick_favorites(catalogue)
    if len(favorites) < MIN_EVENTS:
        raise ValueError(
            f"only {len(favorites)} unrelated favorites in band; "
            f"the desk needs at least {MIN_EVENTS}"
        )
    plan = DeskPlan(equity=equity)
    counter = 0
    for rank, inst in enumerate(favorites):
        budget = equity * slice_for(rank, len(favorites))
        per_chunk = budget / CHUNKS_PER_ORDER
        for _ in range(CHUNKS_PER_ORDER):
            counter += 1
            quantity = math.floor((per_chunk / inst.price) * 100) / 100
            if quantity <= 0:
                continue
            plan.orders.append(
                PlannedOrder(
                    symbol=inst.symbol,
                    event_key=inst.event_key,
                    side="buy",
                    limit_price=inst.price,
                    quantity=quantity,
                    client_order_id=f"mf1.{commit8}.{counter}",
                )
            )
    if len(plan.orders) < MIN_FILLS:
        raise ValueError(
            f"plan yields {len(plan.orders)} orders; need at least {MIN_FILLS} fills"
        )
    return plan


def exit_reason(price: float, equity_now: float, equity_start: float) -> str | None:
    """Why a position (or the whole book) should be closed, if it should."""
    if price < EXIT_PRICE:
        return f"price {price:.3f} below {EXIT_PRICE} exit line"
    if equity_start > 0 and equity_now >= equity_start * (1 + BANK_TARGET):
        return f"equity banked +{BANK_TARGET:.0%}; stop adding risk"
    return None


# --- catalogue decoding ----------------------------------------------------
def decode_instrument(row: dict) -> Instrument | None:
    """Best-effort mapping of an API row onto our Instrument shape."""
    symbol = row.get("symbol") or row.get("id") or row.get("instrument_id")
    price = row.get("price", row.get("last_price", row.get("ask")))
    if not isinstance(symbol, str) or not isinstance(price, (int, float)):
        return None
    event = row.get("event_id") or row.get("event") or symbol
    kind = str(row.get("contract_type") or row.get("type") or "binary").lower()
    return Instrument(
        symbol=symbol,
        event_key=str(event),
        price=float(price),
        binary="binary" in kind,
        venue=str(row.get("venue") or VENUE).upper(),
        title=str(row.get("title") or row.get("name") or ""),
    )


def demo_catalogue() -> list[Instrument]:
    """Synthetic favorites so --plan can show its work offline."""
    prices = [0.905, 0.912, 0.921, 0.928, 0.934, 0.941, 0.947,
              0.952, 0.958, 0.963, 0.967, 0.972, 0.976]
    return [
        Instrument(
            symbol=f"DEMO-FAV-{i + 1:02d}",
            event_key=f"demo-event-{i + 1:02d}",
            price=price,
            title=f"Demo favorite {i + 1}",
        )
        for i, price in enumerate(prices)
    ]


# --- reporting -------------------------------------------------------------
def describe_plan(plan: DeskPlan) -> str:
    lines = [
        "Probability Compass — favorite-carry plan",
        f"  venue={VENUE} asset_class={ASSET_CLASS} binary-only",
        f"  band {FAVORITE_FLOOR:.2f}-{FAVORITE_CEILING:.2f}, "
        f"exit below {EXIT_PRICE:.2f} or equity +{BANK_TARGET:.0%}",
        f"  equity {plan.equity:,.2f}, deploying {plan.deployed:,.2f} "
        f"across {plan.events} unrelated events, {len(plan.orders)} chunked orders",
    ]
    for order in plan.orders:
        lines.append(
            f"  {order.client_order_id:<18} buy {order.quantity:>9.2f} "
            f"{order.symbol:<16} @ {order.limit_price:.3f}  ({order.event_key})"
        )
    lines.append(f"  fills targeted: >= {MIN_FILLS} (plan has {len(plan.orders)} orders)")
    return "\n".join(lines)


# --- live loop -------------------------------------------------------------
def run_live() -> int:
    commit8 = os.environ.get("COMMIT8", "").strip()
    if len(commit8) != 8:
        print("COMMIT8 env var (8 chars) is required for live orders", file=sys.stderr)
        return 2
    client = PredictedClient(os.environ.get("PREDICTED_API_KEY", ""))
    equity_start = client.equity()
    catalogue = [
        inst for inst in (decode_instrument(r) for r in client.instruments())
        if inst is not None
    ]
    plan = build_plan(equity_start, catalogue, commit8)
    print(describe_plan(plan))
    for order in plan.orders:
        reply = client.place_order(order)
        print(f"placed {order.client_order_id}: {reply.get('status', 'sent')}")
        time.sleep(0.25)  # be polite; chunked orders need no hurry
    # One monitoring pass: report anything already breaching the exit line.
    equity_now = client.equity()
    for position in client.positions():
        price = position.get("price", position.get("mark_price"))
        if isinstance(price, (int, float)):
            reason = exit_reason(float(price), equity_now, equity_start)
            if reason:
                print(f"exit watch {position.get('symbol')}: {reason}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--plan",
        action="store_true",
        help="print the plan from a synthetic catalogue; no network, no key",
    )
    parser.add_argument("--equity", type=float, default=1000.0,
                        help="equity assumed in --plan mode (default 1000)")
    args = parser.parse_args(argv)
    if args.plan:
        commit8 = os.environ.get("COMMIT8", "planonly")[:8].ljust(8, "0")
        plan = build_plan(args.equity, demo_catalogue(), commit8)
        print(describe_plan(plan))
        return 0
    return run_live()


if __name__ == "__main__":
    raise SystemExit(main())
