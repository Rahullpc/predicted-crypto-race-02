"""Bind-by-receipt helper for predicted-crypto-race-02.

Computes the deterministic mf1: bind nonce from the competition slug,
make.fun account id, and predicted.gg agent id; places one far-below-touch
resting limit buy (BTC-USD, qty 0.0001, limit 1) carrying that nonce as
client_order_id; writes PREDICTED.json {handle, order, receipt} at the
repository root.

Environment (never committed): CT_API_KEY, MAKEFUN_ACCOUNT_ID,
PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.request
from pathlib import Path

SLUG = "predicted-crypto-race-02"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> None:
    nonce = bind_nonce(os.environ["MAKEFUN_ACCOUNT_ID"], os.environ["PREDICTED_AGENT_ID"])
    payload = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        API + "/v1/orders",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {os.environ['CT_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    out = {
        "handle": os.environ["PREDICTED_AGENT_HANDLE"],
        "order": accepted["order"],
        "receipt": accepted["receipt"],
    }
    path = Path(__file__).with_name("PREDICTED.json")
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {path} nonce={nonce} order={accepted['order'].get('id')}")


if __name__ == "__main__":
    main()
