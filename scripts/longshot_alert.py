#!/usr/bin/env python3
"""Read-only: push a short, plain phone alert (ntfy) when a buy under 25c or an instant (taker) buy fills. `test` sends a test alert."""
import asyncio
import json
import secrets
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kalshi_toolbox.clients.kalshi_client import KalshiClient

# Home dot files: kept out of the repo and out of the Drive copy of this folder.
TOPIC = Path.home() / ".kalshi-alert-topic"
STATE = Path.home() / ".kalshi-alert-state.json"


def is_long_shot(f):
    # A sell also "acquires" the cheap opposite side, so the action check matters.
    return f["action"] == "buy" and float(f[f["outcome_side"] + "_price_dollars"]) < 0.25


RULES = [(is_long_shot, "Long shot"), (lambda f: is_instant(f), "Instant buy")]


def win_lose(n, cents, fee=0.0):
    return f"Win +${n * (100 - cents) / 100 - fee:.2f} \u00b7 Lose -${n * cents / 100 + fee:.2f}"


def message(fills, market):
    """One order's fills -> (title, body, link): a short phone alert a 15-year-old can follow."""
    f = fills[0]
    side = f["outcome_side"]
    n = sum(float(x.get("count_fp") or x.get("count") or 0) for x in fills)
    cost = sum(float(x.get("count_fp") or x.get("count") or 0) * float(x[side + "_price_dollars"]) for x in fills)
    fee = sum(float(x.get("fee_cost") or 0) for x in fills)
    cents = round(cost / n * 100) if n else 0
    broken = [name for broke, name in RULES if any(broke(x) for x in fills)]
    pick = market.get(side + "_sub_title") or ""
    lines = [
        side.upper() + (f": {pick}" if 0 < len(pick) <= 25 else "") + f" \u00b7 {cents}\u00a2 \u00b7 {cents}% chance",
        "This bet: " + win_lose(n, cents, fee),
    ]
    if market.get("close_time"):
        ends = datetime.fromisoformat(market["close_time"].replace("Z", "+00:00")).astimezone()
        lines.append("Ends " + ends.strftime("%b %-d, %-I:%M %p"))
    lines.append("")
    # Examples never go under 25 cents: that would show the long-shot rule broken again.
    if "Long shot" in broken:
        lines += ["BETTER: Skip under 25\u00a2" + (" and use Limit" if "Instant buy" in broken else ""),
                  f"At 25\u00a2: {win_lose(n, 25)} (1 in 4 wins)"]
    else:  # instant buy: a real example, so the steps can use its price
        lo = max(cents - 2, 25)
        # shortcut: Kalshi app button names as described, not checked on a phone; fix if they differ.
        lines += [f"BETTER: Limit at {lo}\u00a2" + (" (lowest your rules allow)" if lo > cents - 2 else ""), win_lose(n, lo),
                  "1 \u203a Tap this alert to open the market",
                  f"2 \u203a Buy {side.upper()}, switch Market to Limit",
                  f"3 \u203a Type {lo}\u00a2, Submit",
                  "4 \u203a Wait for someone to sell at that price"]
    title = " + ".join(broken) + ": " + (market.get("title") or f["ticker"])
    link = "https://kalshi.com/events/" + market["event_ticker"] if market.get("event_ticker") else None
    return title, "\n".join(lines), link


def is_instant(f):
    return f["action"] == "buy" and f["is_taker"]


def send(title, text, link=None):
    if not TOPIC.exists():
        TOPIC.touch(mode=0o600)
        TOPIC.write_text("kalshi-" + secrets.token_hex(8))
    # Title and link go in the address: headers can't carry every character a market name has.
    q = {"title": title, "priority": "high"} | ({"click": link} if link else {})
    req = urllib.request.Request(
        "https://ntfy.sh/" + TOPIC.read_text().strip() + "?" + urllib.parse.urlencode(q), data=text.encode()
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
        new = [f for f in fills if f["fill_id"] not in st["seen"]]
        # One alert per order, however many pieces it filled in.
        old = set(st["seen"].values())
        orders = {}
        for f in new:
            if f["order_id"] not in old and any(broke(f) for broke, _ in RULES):
                orders.setdefault(f["order_id"], []).append(f)
        msgs = []
        for fs in orders.values():
            try:
                market = (await client.get_market(fs[0]["ticker"]))["market"]
            except Exception:  # still warn, just without the market name and end time
                market = {}
            msgs.append(message(fs, market))
    finally:
        await client.close()
    for m in msgs:  # one alert per order
        send(*m)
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
    sample = [{**b, "ticker": "KXT-1", "count_fp": "3", "fee_cost": "0.02", "is_taker": True}]
    title, body, link = message(sample, {"title": "Will it rain?", "yes_sub_title": "Rain", "event_ticker": "KXT"})
    assert title == "Long shot + Instant buy: Will it rain?" and link == "https://kalshi.com/events/KXT"
    assert body == ("YES: Rain \u00b7 8\u00a2 \u00b7 8% chance\n"
                    "This bet: Win +$2.74 \u00b7 Lose -$0.26\n\n"
                    "BETTER: Skip under 25\u00a2 and use Limit\n"
                    "At 25\u00a2: Win +$2.25 \u00b7 Lose -$0.75 (1 in 4 wins)"), body  # no example price, no steps
    one = message([{**sample[0], "yes_price_dollars": "0.26"}], {})
    assert one[0] == "Instant buy: KXT-1" and one[2] is None  # market lookup failed
    assert "BETTER: Limit at 25\u00a2 (lowest your rules allow)\nWin +$2.25 \u00b7 Lose -$0.75\n1 \u203a" in one[1] and "Type 25\u00a2" in one[1]
    assert "BETTER: Limit at 29\u00a2\n" in message([{**sample[0], "yes_price_dollars": "0.31"}], {})[1]
    if sys.argv[1:] == ["test"]:
        for t, b2, l2 in [(title, body, link), one]:
            send("TEST: " + t, "Not a real trade.\n\n" + b2, l2)
        print(TOPIC.read_text())
    else:
        asyncio.run(check())
