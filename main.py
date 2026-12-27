#!/usr/bin/env python3
"""Probability Compass — entrypoint.

Validates the predicted.gg bind file (PREDICTED.json) and copies it to
the grader output directory. Pure stdlib, no network.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIND_NAME = "PREDICTED.json"
ORDER_PREFIX = "mf1:"


def load_bind(path):
    """Read and parse the bind JSON, returning the decoded object."""
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8"))


def check_bind(doc):
    """Return a list of validation problems; empty means the bind is sound."""
    problems = []
    if not isinstance(doc, dict):
        return ["bind root is not an object"]

    handle = doc.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        problems.append("handle missing or empty")

    order = doc.get("order")
    if not isinstance(order, dict):
        problems.append("order missing")
    else:
        cid = order.get("client_order_id")
        if not isinstance(cid, str) or not cid.startswith(ORDER_PREFIX):
            problems.append("order.client_order_id must start with 'mf1:'")
        elif len(cid) <= len(ORDER_PREFIX):
            problems.append("order.client_order_id has no suffix after 'mf1:'")

    receipt = doc.get("receipt")
    if not isinstance(receipt, dict):
        problems.append("receipt missing")
    else:
        sig = receipt.get("signature")
        if not isinstance(sig, str) or not sig.strip():
            problems.append("receipt.signature missing or empty")

    return problems


def pick_output_dir():
    """Prefer /output when writable, else fall back to ./output."""
    primary = Path("/output")
    try:
        primary.mkdir(parents=True, exist_ok=True)
        probe = primary / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return primary
    except OSError:
        fallback = Path.cwd() / "output"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def main(argv=None):
    src = HERE / BIND_NAME
    if not src.is_file():
        print(f"error: {BIND_NAME} not found next to main.py", file=sys.stderr)
        return 1

    try:
        doc = load_bind(src)
    except (OSError, ValueError) as exc:
        print(f"error: cannot parse {BIND_NAME}: {exc}", file=sys.stderr)
        return 1

    problems = check_bind(doc)
    if problems:
        for item in problems:
            print(f"error: invalid bind: {item}", file=sys.stderr)
        return 1

    dest_dir = pick_output_dir()
    dest = dest_dir / BIND_NAME
    # Byte-exact copy: the grader compares the bind as submitted.
    dest.write_bytes(src.read_bytes())
    if dest.stat().st_size != src.stat().st_size:
        print("error: copied bind size mismatch", file=sys.stderr)
        return 1

    handle = doc["handle"]
    cid = doc["order"]["client_order_id"]
    sig = doc["receipt"]["signature"]
    print("Probability Compass bind OK")
    print(f"  handle          : {handle}")
    print(f"  client_order_id : {cid}")
    print(f"  signature       : {sig[:16]}... ({len(sig)} chars)")
    print(f"  copied          : {src} -> {dest} ({dest.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
