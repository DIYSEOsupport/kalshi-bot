"""Same replay as backtest.py, minute by minute, on the 15-minute crypto markets.
usage: backtest15.py <days back>"""
import json, sys, time
here = __file__.rsplit("/", 1)[0]
exec(open(f"{here}/backtest.py").read().split("random.seed(7)")[0])

days = int(sys.argv[1])
now = int(time.time())
t0 = time.time()
rows, n_markets = [], 0
for coin in ("BTC", "ETH", "SOL", "XRP"):
    ms, cursor = [], None
    while True:
        r = get("/markets", series_ticker=f"KX{coin}15M", status="settled", limit=1000,
                min_close_ts=now - days * 86400, max_close_ts=now - 3600, **({"cursor": cursor} if cursor else {}))
        if not r:
            sys.exit(f"could not list {coin} markets")
        ms += r["markets"]
        cursor = r.get("cursor")
        if not cursor or not r["markets"]:
            break
    ms = sorted((m for m in ms if m.get("result") in ("yes", "no")), key=lambda m: m["close_time"])
    batches, b = [], []
    for m in ms:
        # the endpoint caps tickers x minutes at 10,000
        if b and (len(b) + 1) * ((ts(m["close_time"]) - ts(b[0]["open_time"])) / 60 + 2) > 9500:
            batches.append(b)
            b = []
        b.append(m)
    if b:
        batches.append(b)
    before = len(rows)
    for b in batches:
        r = get("/markets/candlesticks", market_tickers=",".join(m["ticker"] for m in b),
                start_ts=int(ts(b[0]["open_time"])), end_ts=int(ts(b[-1]["close_time"])) + 60, period_interval=1)
        if not r:
            continue
        by = {x.get("market_ticker") or x.get("ticker"): x["candlesticks"] for x in r["markets"]}
        for m in b:
            o = ts(m["open_time"])
            c = [x for x in by.get(m["ticker"]) or [] if o < x["end_period_ts"] <= ts(m["close_time"]) + 60]
            if not c:
                continue
            n_markets += 1
            # expiry as known at the time: these are scheduled for 15 minutes even if they closed early
            hit = first_buy({**m, "can_close_early": True}, c)
            if hit:
                price, filled = hit
                net = (100 if m["result"] == "no" else 0) - price - fee_cents(price)
                rows.append({"coin": coin, "ticker": m["ticker"], "price": price,
                             "filled": filled, "result": m["result"], "net": net})
    print(f"{coin}: {len(ms)} markets, {len(rows)-before} buys, {time.time()-t0:.0f}s", flush=True)

def line(name, rs):
    if not rs:
        return print(f"{name}: no trades")
    won = sum(r["result"] == "no" for r in rs)
    net = sum(r["net"] for r in rs)
    cost = sum(r["price"] for r in rs)
    print(f"{name}: {len(rs)} trades, {won} won, {len(rs)-won} lost ({100*won/len(rs):.1f}% won), "
          f"avg price {cost/len(rs):.1f}c, net {net/100:+.2f} dollars at 1 contract each, {100*net/cost:+.2f}% of money used")

print(f"\n{n_markets} finished 15-minute markets tested, {errors} failed requests, {time.time()-t0:.0f}s")
line("if every order filled", rows)
filled = [r for r in rows if r["filled"]]
line("only orders that would have filled", filled)
for coin in ("BTC", "ETH", "SOL", "XRP"):
    line(f"  {coin}, filled", [r for r in filled if r["coin"] == coin])
json.dump(rows, open(f"{here}/rows15-{days}d.json", "w"), indent=1)
