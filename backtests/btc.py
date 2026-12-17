"""Practice-only backtest: buy Kalshi 15-minute Bitcoin contracts when the Coinbase price says Kalshi is lagging.
Public data, no key, no orders."""
import json, math, statistics, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

B = "https://api.elections.kalshi.com/trade-api/v2"
DAYS = 30

def get(url, **q):
    for i in range(5):
        try:
            time.sleep(0.15)
            req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(q)}", headers={"User-Agent": "backtest"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            err = e
            time.sleep(2 ** i)
    sys.exit(f"gave up on {url}: {err}")  # a partial test would give a misleading score

def ts(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())

def fee(cost):
    return math.ceil(round(7 * cost * (1 - cost), 9)) / 100

def p_up(move, sigma, minutes_left):
    # settlement is the average of the last minute, which has about 1/3 the variance of a point price
    return 0.5 * (1 + math.erf(move / (sigma * math.sqrt(minutes_left - 2 / 3) * math.sqrt(2))))

assert abs(p_up(0, 0.001, 5) - 0.5) < 1e-9 and p_up(0.003, 0.001, 2) > 0.95 > p_up(0.0005, 0.001, 10)

now = int(time.time()) // 60 * 60 - 3600 - int(sys.argv[1]) * 86400  # argv: end this many days ago
start = now - DAYS * 86400
price = {}  # minute END time -> Coinbase close
a = start - 7200
while a < now:
    b = min(a + 290 * 60, now)
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
    for t, lo, hi, op, cl, vol in get("https://api.exchange.coinbase.com/products/BTC-USD/candles",
                                      granularity=60, start=iso(a), end=iso(b)):
        price[t + 60] = cl
    a = b
print(f"{len(price)} minutes of Bitcoin prices", flush=True)

ms, cursor = [], None
while True:
    r = get(f"{B}/markets", series_ticker="KXBTC15M", status="settled", limit=1000,
            min_close_ts=start, max_close_ts=now, **({"cursor": cursor} if cursor else {}))
    ms += r["markets"]
    cursor = r.get("cursor")
    if not cursor or not r["markets"]:
        break
ms = sorted((m for m in ms if m.get("result") in ("yes", "no")), key=lambda m: m["close_time"])
batches, b = [], []
for m in ms:
    if b and (len(b) + 1) * ((ts(m["close_time"]) - ts(b[0]["open_time"])) / 60 + 2) > 9500:
        batches.append(b)
        b = []
    b.append(m)
if b:
    batches.append(b)

runs = {(th, late): [] for th in (0.05, 0.10) for late in (0, 1)}
n = agree = 0
for b in batches:
    r = get(f"{B}/markets/candlesticks", market_tickers=",".join(m["ticker"] for m in b),
            start_ts=ts(b[0]["open_time"]), end_ts=ts(b[-1]["close_time"]) + 60, period_interval=1)
    by = {x.get("market_ticker") or x.get("ticker"): x["candlesticks"] for x in r["markets"]}
    for m in b:
        o = ts(m["open_time"])
        end = o + 900
        if o not in price or end not in price:
            continue
        q = {}
        for c in by.get(m["ticker"]) or []:
            q[c["end_period_ts"]] = (float((c.get("yes_bid") or {}).get("close_dollars") or 0),
                                     float((c.get("yes_ask") or {}).get("close_dollars") or 1))
        if not q:
            continue
        n += 1
        yes = m["result"] == "yes"
        agree += (price[end] > price[o]) == yes  # only a check that the clocks line up; never used to trade
        done = set()
        for k in range(1, 13):
            t = o + 60 * k
            past = [math.log(price[x] / price[x - 60]) for x in range(t - 3540, t + 1, 60) if x in price and x - 60 in price]
            if t not in q or t not in price or len(past) < 40:
                continue
            p = p_up(math.log(price[t] / price[o]), statistics.stdev(past) or 1e-6, 15 - k)
            bid, ask = q[t]
            sides = [(p - c - fee(c), s) for s, c, p in (("yes", ask, p), ("no", round(1 - bid, 4), 1 - p)) if 0 < c < 1]
            if not sides:
                continue
            edge, side = max(sides)
            for (th, late), rows in runs.items():
                if (th, late) in done or edge < th:
                    continue
                at = t + 60 * late
                if at not in q:
                    continue
                cost = q[at][1] if side == "yes" else round(1 - q[at][0], 4)
                if not 0 < cost < 1:
                    continue
                won = yes == (side == "yes")
                rows.append((cost, won, won - cost - fee(cost)))
                done.add((th, late))

print(f"{n} finished markets; Coinbase direction matched Kalshi's answer {100*agree/max(n,1):.1f}% of the time")
for (th, late), rows in runs.items():
    label = f"{th*100:.0f}c+ gap, {'bought a minute late' if late else 'bought instantly'}"
    if not rows:
        print(f"{label}: no trades")
        continue
    cost, won, net = sum(x[0] for x in rows), sum(x[1] for x in rows), sum(x[2] for x in rows)
    print(f"{label}: {len(rows)} trades, {won} won ({100*won/len(rows):.0f}%), avg price {100*cost/len(rows):.0f}c, "
          f"net {net:+.2f} dollars at 1 contract each, {100*net/cost:+.1f}% of money used")
