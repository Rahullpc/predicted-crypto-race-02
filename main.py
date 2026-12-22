"""Selat Tenang Crypto entrypoint.

The graded artifact of this entry is the bind receipt: PREDICTED.json
ties the make.fun account to the live predicted.gg paper agent
"Selat Tenang Crypto" (handle selat-tenang-crypto), whose trend-gated
BTC/ETH/SOL bot trades on the entrant's own machine. This sandbox has
no network, so the entrypoint's one job is to validate that receipt
and hand it to the grader through the output directory.
"""

import json
import os
import sys
from pathlib import Path

REQUIRED_FIELDS = ("handle", "order", "receipt")


def load_receipt(bot_dir):
    """Read and sanity-check the bind receipt sitting in the repo root."""
    path = bot_dir / "PREDICTED.json"
    raw = path.read_bytes()
    if len(raw) >= 16 * 1024:
        raise ValueError(f"PREDICTED.json is {len(raw)} bytes, over the 16 KiB cap")
    receipt = json.loads(raw.decode("utf-8"))
    missing = [name for name in REQUIRED_FIELDS if not receipt.get(name)]
    if missing:
        raise ValueError(f"PREDICTED.json lacks fields: {', '.join(missing)}")
    order = receipt["order"]
    signed = receipt["receipt"]
    if order.get("agent_id") != signed.get("agent_id"):
        raise ValueError("order and signed receipt name different agents")
    tag = str(order.get("client_order_id", ""))
    if not tag.startswith("mf1:") or len(tag) != 44:
        raise ValueError(f"unexpected bind tag shape: {tag!r}")
    if signed.get("client_order_id") != tag:
        raise ValueError("signed receipt does not commit to the bind order tag")
    return raw, receipt


def main():
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    try:
        raw, receipt = load_receipt(bot_dir)
    except (OSError, ValueError) as exc:
        print(f"bind receipt rejected: {exc}", file=sys.stderr)
        return 1
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "PREDICTED.json").write_bytes(raw)
    print(
        "Selat Tenang Crypto bind receipt delivered: "
        f"handle={receipt['handle']} agent={receipt['order']['agent_id']} "
        f"tag={receipt['order']['client_order_id']} bytes={len(raw)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
