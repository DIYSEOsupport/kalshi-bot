#!/usr/bin/env python3
"""Read-only: push a vague phone alert (ntfy) when a buy under 25c or an instant (taker) buy fills. `test` sends a test alert."""
import asyncio
import json
import secrets
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kalshi_toolbox.clients.kalshi_client import KalshiClient

# Home dot files: kept out of the repo and out of the Drive copy of this folder.
TOPIC = Path.home() / ".kalshi-alert-topic"
STATE = Path.home() / ".kalshi-alert-state.json"


def is_long_shot(f):
    # A sell also "acquires" the cheap opposite side, so the action check matters.
    return f["action"] == "buy" and float(f[f["outcome_side"] + "_price_dollars"]) < 0.25


def describe(f):
    side = f["outcome_side"]
    return f"you bought {side.upper()} on {f['ticker']} at {round(float(f[side + '_price_dollars']) * 100)} cents"


def is_instant(f):
    return f["action"] == "buy" and f["is_taker"]


def send(text):
    if not TOPIC.exists():
        TOPIC.touch(mode=0o600)
        TOPIC.write_text("kalshi-" + secrets.token_hex(8))
    req = urllib.request.Request(
        "https://ntfy.sh/" + TOPIC.read_text().strip(),
        data=text.encode(),
        headers={"Title": "Kalshi rule", "Priority": "high"},
    )
    urllib.request.urlopen(req, timeout=15).close()


async def check():
    now = int(time.time())
    if not STATE.exists():
        STATE.write_text(json.dumps({"start": now, "since": now, "seen": {}}))
    st = json.loads(STATE.read_text())
    client, fills, cursor = KalshiClient(), [], None
    try:
        while True:
            params = {"limit": 200, "min_ts": max(st["start"], st["since"] - 600)}
            if cursor:
                params["cursor"] = cursor
            r = await client._make_authenticated_request(
                "GET", "/trade-api/v2/portfolio/fills", params=params
            )
            page = r.get("fills") or []
            fills += page
            cursor = r.get("cursor")
            if not cursor or not page:
                break
    finally:
        await client.close()
    new = [f for f in fills if f["fill_id"] not in st["seen"]]
    # One alert per order, however many pieces it filled in.
    old = set(st["seen"].values())
    msgs = []
    for broke, head, why in [
        (is_long_shot, "Long shot", "chance to win is under 25%. Your rule: nothing under 25 cents."),
        (is_instant, "Instant buy", "it filled at once at the market price, which costs more in fees. Your rule: set a price and let the order wait."),
    ]:
        first = {}
        for f in new:
            if broke(f) and f["order_id"] not in old:
                first.setdefault(f["order_id"], f)
        msgs += [f"{head}: {describe(f)}. {why}" for f in first.values()]
    if msgs:
        send("\n".join(msgs))
    # State moves only after the alert went out, so a failed send is retried.
    st["seen"].update({f["fill_id"]: f["order_id"] for f in new})
    st["since"] = now
    STATE.write_text(json.dumps(st))


if __name__ == "__main__":
    b = {"action": "buy", "outcome_side": "yes", "yes_price_dollars": "0.08"}
    assert is_long_shot(b)
    assert not is_long_shot({**b, "yes_price_dollars": "0.25"})
    assert not is_long_shot({**b, "action": "sell"})
    assert is_instant({**b, "is_taker": True})
    assert not is_instant({**b, "is_taker": False})
    assert not is_instant({**b, "action": "sell", "is_taker": True})
    assert describe({**b, "ticker": "KXT-1", "no_price_dollars": "0.0660", "outcome_side": "no"}) == "you bought NO on KXT-1 at 7 cents"
    if sys.argv[1:] == ["test"]:
        send("Test. Your long-shot warning works.")
        print(TOPIC.read_text())
    else:
        asyncio.run(check())
