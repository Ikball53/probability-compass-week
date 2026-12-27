#!/usr/bin/env python3
"""Probability Compass — favorite-carry desk for predicted.gg.

Idea: binary prediction favorites priced 0.90-0.98 resolve YES far more
often than their price implies when the event is unrelated to the rest
of the book. Carry 10-15 such favorites from unrelated events, sized
3-6% of equity each, entered in chunks so one fill never moves us.
Bank a position at +2%, cut it if it slips under 0.82, and keep at
least 10 fills working so a single upset cannot sink the week.

Only asset_class "prediction", binary outcomes, venue POLYMARKET.
API key comes from PREDICTED_API_KEY; order tags are mf1.<commit8>.<n>
with commit8 from the COMMIT8 environment variable.

Run `python3 strategy.py --plan` for an offline plan (no network).
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = os.environ.get("PREDICTED_API_BASE", "https://api.predicted.gg")
FAVORITE_LOW = 0.90
FAVORITE_HIGH = 0.98
EXIT_FLOOR = 0.82
BANK_GAIN = 0.02
MIN_POSITIONS = 10
MAX_POSITIONS = 15
MIN_FILLS = 10
SIZE_LOW = 0.03
SIZE_HIGH = 0.06
CHUNKS = 3


def commit_tag(index):
    """Build the mf1.<commit8>.<n> client tag for order number index."""
    commit8 = (os.environ.get("COMMIT8") or "local000")[:8]
    return f"mf1.{commit8}.{index}"


def api_key():
    key = os.environ.get("PREDICTED_API_KEY", "").strip()
    if not key:
        raise SystemExit("PREDICTED_API_KEY is not set")
    return key


def call_api(method, path, payload=None):
    """One JSON request against predicted.gg via urllib."""
    url = API_BASE.rstrip("/") + path
    body = None
    headers = {
        "Authorization": f"Bearer {api_key()}",
        "Accept": "application/json",
    }
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise SystemExit(f"{method} {path} failed: HTTP {exc.code} {detail}")
    except urllib.error.URLError as exc:
        raise SystemExit(f"{method} {path} failed: {exc.reason}")


def fetch_instruments():
    data = call_api("GET", "/instruments")
    return data.get("instruments", data) if isinstance(data, dict) else data


def fetch_positions():
    data = call_api("GET", "/positions")
    return data.get("positions", data) if isinstance(data, dict) else data


def fetch_equity():
    data = call_api("GET", "/equity")
    if isinstance(data, dict):
        for field in ("equity", "balance", "available", "cash"):
            if isinstance(data.get(field), (int, float)):
                return float(data[field])
    raise SystemExit(f"cannot read equity from response: {data!r:.200}")


def place_order(instrument_id, side, notional, index):
    payload = {
        "instrument_id": instrument_id,
        "side": side,
        "notional": round(notional, 2),
        "client_order_id": commit_tag(index),
        "tag": commit_tag(index),
    }
    return call_api("POST", "/orders", payload)


def is_eligible(inst):
    """Prediction binary on POLYMARKET, favorite side priced 0.90-0.98."""
    if not isinstance(inst, dict):
        return False
    if str(inst.get("asset_class", "")).lower() != "prediction":
        return False
    if str(inst.get("venue", "")).upper() != "POLYMARKET":
        return False
    outcome = str(inst.get("outcome_type") or inst.get("type") or "binary").lower()
    if outcome not in ("binary", "yes_no", "yes/no"):
        return False
    price = favorite_price(inst)
    return price is not None and FAVORITE_LOW <= price <= FAVORITE_HIGH


def favorite_price(inst):
    for field in ("price", "last_price", "mid", "yes_price", "bid"):
        value = inst.get(field)
        if isinstance(value, (int, float)) and 0 < value < 1:
            return float(value)
    return None


def event_key(inst):
    """Group key so we never stack two legs of the same event."""
    for field in ("event_id", "event", "market_id", "question_id"):
        if inst.get(field):
            return str(inst[field])
    return str(inst.get("id") or inst.get("instrument_id") or id(inst))


def pick_favorites(instruments, held_events):
    """Cheapest favorites first (most carry), one per unrelated event."""
    eligible = [i for i in instruments if is_eligible(i)]
    eligible.sort(key=lambda i: favorite_price(i))
    picked, seen = [], set(held_events)
    for inst in eligible:
        key = event_key(inst)
        if key in seen:
            continue
        seen.add(key)
        picked.append(inst)
        if len(picked) >= MAX_POSITIONS:
            break
    return picked


def position_size(equity, price):
    """3-6% of equity, scaled up as the favorite gets cheaper."""
    span = FAVORITE_HIGH - FAVORITE_LOW
    weight = (FAVORITE_HIGH - price) / span if span else 0.5
    fraction = SIZE_LOW + weight * (SIZE_HIGH - SIZE_LOW)
    return equity * fraction


def exit_reason(position):
    """Bank at +2%, cut under 0.82; otherwise keep carrying."""
    entry = position.get("entry_price") or position.get("avg_price")
    now = position.get("mark_price") or position.get("price")
    if not isinstance(entry, (int, float)) or not isinstance(now, (int, float)):
        return None
    if now < EXIT_FLOOR:
        return f"cut: {now:.3f} under floor {EXIT_FLOOR}"
    if entry > 0 and (now - entry) / entry >= BANK_GAIN:
        return f"bank: +{(now - entry) / entry:.2%} reached"
    return None


def print_plan():
    print("Probability Compass — offline plan")
    print(f"  universe   : asset_class=prediction, binary, venue=POLYMARKET only")
    print(f"  favorites  : price {FAVORITE_LOW:.2f}-{FAVORITE_HIGH:.2f}")
    print(f"  book       : {MIN_POSITIONS}-{MAX_POSITIONS} unrelated events")
    print(f"  sizing     : {SIZE_LOW:.0%}-{SIZE_HIGH:.0%} of equity each, {CHUNKS} chunks")
    print(f"  exits      : cut under {EXIT_FLOOR:.2f}, bank at +{BANK_GAIN:.0%}")
    print(f"  fills      : keep >= {MIN_FILLS} fills working")
    print(f"  order tag  : {commit_tag(1)} (mf1.<commit8>.<n>, COMMIT8 env)")
    print(f"  api key    : PREDICTED_API_KEY env")
    print(f"  endpoints  : GET /instruments /positions /equity, POST /orders")
    return 0


def run_live():
    equity = fetch_equity()
    positions = fetch_positions()
    instruments = fetch_instruments()
    print(f"equity {equity:.2f}, open positions {len(positions)}")

    order_index = 1
    fills = 0
    held_events = set()
    for pos in positions:
        held_events.add(event_key(pos))
        reason = exit_reason(pos)
        if reason:
            inst_id = pos.get("instrument_id") or pos.get("id")
            notional = float(pos.get("notional") or pos.get("value") or 0)
            print(f"exit {inst_id}: {reason}")
            if inst_id and notional > 0:
                place_order(inst_id, "sell", notional, order_index)
                order_index += 1
                fills += 1
                held_events.discard(event_key(pos))

    room = MAX_POSITIONS - len([p for p in positions if not exit_reason(p)])
    favorites = pick_favorites(instruments, held_events)[: max(room, 0)]
    if len(positions) - fills + len(favorites) < MIN_POSITIONS:
        print(f"warning: only {len(favorites)} fresh favorites available")

    for inst in favorites:
        price = favorite_price(inst)
        total = position_size(equity, price)
        chunk = total / CHUNKS
        inst_id = inst.get("id") or inst.get("instrument_id")
        print(f"buy {inst_id} @ {price:.3f}: {total:.2f} in {CHUNKS} chunks")
        for _ in range(CHUNKS):
            place_order(inst_id, "buy", chunk, order_index)
            order_index += 1
            fills += 1

    print(f"done: {fills} fills this run (target >= {MIN_FILLS})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", action="store_true",
                        help="print the offline plan and exit (no network)")
    args = parser.parse_args(argv)
    if args.plan:
        return print_plan()
    return run_live()


if __name__ == "__main__":
    raise SystemExit(main())
