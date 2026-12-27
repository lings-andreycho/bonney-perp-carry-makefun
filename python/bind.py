"""Bind this entry to its predicted.gg agent by receipt.

Places one resting BTC-USD limit buy at $1 (far below touch, never
fills) carrying the deterministic mf1:<base32> nonce, then writes
PREDICTED.json at the repository root from the signed receipt.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. COMPETITION_SLUG defaults to
predicted-perps-week-01. PREDICTED_OUT defaults to ../PREDICTED.json.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(slug: str, account_id: str, agent_id: str) -> str:
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    slug = os.environ.get("COMPETITION_SLUG", "predicted-perps-week-01")
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    body = {
        "client_order_id": nonce(slug, os.environ["MAKEFUN_ACCOUNT_ID"], os.environ["PREDICTED_AGENT_ID"]),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = Request(
        f"{API}/v1/orders",
        data=json.dumps(body).encode(),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "bonney-perp-carry-bind/1.0",
            "Authorization": f"Bearer {os.environ['CT_API_KEY']}",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=30) as resp:
            accepted = json.loads(resp.read().decode())
    except HTTPError as err:
        print(f"HTTP {err.code}: {err.read().decode(errors='replace')[:400]}", file=sys.stderr)
        return 1
    out = Path(os.environ.get("PREDICTED_OUT", "../PREDICTED.json"))
    out.write_text(json.dumps(
        {"handle": handle, "order": accepted["order"], "receipt": accepted["receipt"]},
        indent=2,
    ) + "\n")
    print(f"bound @{handle} nonce={body['client_order_id']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
