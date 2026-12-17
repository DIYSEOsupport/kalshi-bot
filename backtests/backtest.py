"""Replay the safe compounder's own picking code over settled Kalshi markets. Public data, no key, no orders.
usage: backtest.py <number of 10-minute close windows>"""
import asyncio, json, logging, random, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/home/isthismylife37/kalshi-bot")
sys.path.insert(0, "/home/isthismylife37/kalshi-bot/scripts")
from kalshi_toolbox.strategies import safe_compounder as sc
from scoreboard import fee_cents
logging.disable(logging.CRITICAL)

B = "https://api.elections.kalshi.com/trade-api/v2"
errors = 0

def get(path, **q):
    global errors
    url = f"{B}{path}?{urllib.parse.urlencode(q)}"
    for i in range(5):
        try:
            time.sleep(0.12)
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            err = e
            time.sleep(2 ** i)
    errors += 1
    print("failed:", path, err, file=sys.stderr)

def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

class Book:
    ob = None
    async def get_orderbook(self, ticker, depth=10):
        return {"orderbook_fp": self.ob}

book = Book()
bot = sc.SafeCompounder(book)

def first_buy(mk, candles):
    """(price in cents, filled?) at the first hour the bot's rules say buy, else None."""
    close = ts(mk["close_time"])
    sched = close
    if mk.get("can_close_early") and mk.get("expected_expiration_time"):
        sched = max(close, ts(mk["expected_expiration_time"]))
    vol = float(mk["volume_fp"]) - sum(float(c.get("volume_fp") or 0) for c in candles)
    last = 0.0
    for i, c in enumerate(candles):
        vol += float(c.get("volume_fp") or 0)
        p = c.get("price") or {}
        last = float(p.get("close_dollars") or p.get("previous_dollars") or last)
        t = c["end_period_ts"]
        bid = float((c.get("yes_bid") or {}).get("close_dollars") or 0)
        ask = float((c.get("yes_ask") or {}).get("close_dollars") or 1)
        if t >= close or bid <= 0 or not 0 < last <= 0.20:
            continue
        expiry = datetime.now(timezone.utc) + timedelta(seconds=sched - t)
        cands = bot._find_no_candidates([{**mk, "volume_fp": vol, "last_price_dollars": last,
                                          "close_time": expiry.isoformat()}])
        if not cands:
            continue
        # shortcut: history has no order book depth, so assume equal size on both best quotes
        book.ob = {"yes_dollars": [[bid, 100]], "no_dollars": [[round(1 - ask, 4), 100]] if ask < 1 else []}
        opps = asyncio.run(bot._check_orderbook_and_price(cands))
        if opps:
            price = round(opps[0]["our_price"] * 100, 2)
            need = 1 - price / 100 - 1e-9
            filled = any(float((d.get("price") or {}).get("high_dollars") or 0) >= need for d in candles[i + 1:])
            return price, filled
    return None

random.seed(7)
start, end = ts("2026-10-19T00:00:00Z"), time.time() - 2 * 86400
rows, seen, n_markets = [], set(), 0
windows = int(sys.argv[1])
t0 = time.time()
for w in range(windows):
    a = int(random.uniform(start, end))
    ms, cursor = [], None
    for _ in range(5):
        r = get("/markets", status="settled", limit=1000, min_close_ts=a, max_close_ts=a + 600,
                mve_filter="exclude", **({"cursor": cursor} if cursor else {}))
        if not r:
            break
        ms += r["markets"]
        cursor = r.get("cursor")
        if not cursor or not r["markets"]:
            break
    ms = [m for m in ms if m["ticker"] not in seen and m.get("result") in ("yes", "no")
          and float(m.get("volume_fp") or 0) >= 10 and not sc.should_skip(m["ticker"])
          and ts(m["close_time"]) - ts(m["open_time"]) > 2 * 3600]
    random.shuffle(ms)
    ms = ms[:25]
    if not ms:
        continue
    r = get("/markets/candlesticks", market_tickers=",".join(m["ticker"] for m in ms),
            start_ts=a - 14 * 86400, end_ts=a + 600, period_interval=60)
    if not r:
        continue
    by = {x.get("market_ticker") or x.get("ticker"): x["candlesticks"] for x in r["markets"]}
    for m in ms:
        seen.add(m["ticker"])
        c = by.get(m["ticker"])
        if not c:
            continue
        n_markets += 1
        hit = first_buy(m, c)
        if hit:
            price, filled = hit
            net = (100 if m["result"] == "no" else 0) - price - fee_cents(price)
            rows.append({"ticker": m["ticker"], "title": m.get("title"), "price": price,
                         "filled": filled, "result": m["result"], "net": net})
    if (w + 1) % 20 == 0:
        print(f"{w+1}/{windows} windows, {n_markets} markets, {len(rows)} buys, {time.time()-t0:.0f}s", flush=True)

def line(name, rs):
    if not rs:
        return print(f"{name}: no trades")
    won = sum(r["result"] == "no" for r in rs)
    net = sum(r["net"] for r in rs)
    cost = sum(r["price"] for r in rs)
    print(f"{name}: {len(rs)} trades, {won} won, {len(rs)-won} lost ({100*won/len(rs):.1f}% won), "
          f"avg price {cost/len(rs):.1f}c, net {net/100:+.2f} dollars at 1 contract each, {100*net/cost:+.2f}% of money used")

print(f"\n{n_markets} finished markets tested, {errors} failed requests, {time.time()-t0:.0f}s")
line("if every order filled", rows)
line("only orders that would have filled", [r for r in rows if r["filled"]])
json.dump(rows, open(__file__.replace("backtest.py", f"rows-{windows}.json"), "w"), indent=1)
