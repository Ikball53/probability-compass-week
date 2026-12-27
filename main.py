#!/usr/bin/env python3
"""Probability Compass — make.fun entrypoint.

The graded artefact is the bound race record that sits beside this file.
This script sanity-checks that record, then stages an untouched copy where
the grader expects to find it. Nothing here talks to the network and
nothing reads credentials: the trading logic lives in strategy.py, while
this file is only a careful courier for PREDICTED.json.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

BIND_NAME = "PREDICTED.json"
TAG_PREFIX = "mf1:"


class BindProblem(RuntimeError):
    """Raised when the bound race record does not look trustworthy."""


def load_bind(bind_path: Path) -> dict:
    """Parse the bind file, refusing anything that is not a JSON object."""
    if not bind_path.is_file():
        raise BindProblem(f"missing bind file: {bind_path}")
    try:
        parsed = json.loads(bind_path.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BindProblem(f"bind file is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise BindProblem("bind file must contain a JSON object")
    return parsed


def check_handle(record: dict) -> str:
    handle = record.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        raise BindProblem("handle must be a non-empty string")
    return handle.strip()


def check_order_tag(record: dict) -> str:
    order = record.get("order")
    if not isinstance(order, dict):
        raise BindProblem("order must be an object")
    tag = order.get("client_order_id")
    if not isinstance(tag, str) or not tag.startswith(TAG_PREFIX):
        raise BindProblem(f"order.client_order_id must start with {TAG_PREFIX!r}")
    return tag


def check_receipt(record: dict) -> str:
    receipt = record.get("receipt")
    if not isinstance(receipt, dict):
        raise BindProblem("receipt must be an object")
    signature = receipt.get("signature")
    if signature is None or (isinstance(signature, str) and not signature.strip()):
        raise BindProblem("receipt.signature is missing")
    return str(signature)


def stage_copy(source: Path) -> Path:
    """Copy the bind to /output, degrading to ./output when / is read-only."""
    candidates = [Path("/output"), Path.cwd() / "output"]
    last_error: OSError | None = None
    for folder in candidates:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            destination = folder / BIND_NAME
            shutil.copyfile(source, destination)
            # Prove the staged copy is byte-identical before claiming success.
            if hashlib.sha256(destination.read_bytes()).digest() != hashlib.sha256(
                source.read_bytes()
            ).digest():
                raise BindProblem(f"staged copy at {destination} differs from source")
            return destination
        except OSError as exc:  # permission, read-only fs, etc.
            last_error = exc
            continue
    raise BindProblem(f"could not stage {BIND_NAME}: {last_error}")


def main() -> int:
    here = Path(__file__).resolve().parent
    source = here / BIND_NAME
    try:
        record = load_bind(source)
        handle = check_handle(record)
        tag = check_order_tag(record)
        signature = check_receipt(record)
        staged = stage_copy(source)
    except BindProblem as problem:
        print(f"probability-compass: {problem}", file=sys.stderr)
        return 1
    print(
        f"probability-compass: handle={handle} tag={tag} "
        f"receipt={signature[:12]}... staged={staged}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
