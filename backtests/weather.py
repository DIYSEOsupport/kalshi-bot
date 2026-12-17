"""Practice-only backtest: buy Kalshi daily-high-temperature contracts when day-old forecasts say they're cheap.
Public data, no key, no orders. At 9am local on the day, using only what was known by then."""
import json, math, statistics, sys, time, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

CITIES = {  # series: (name, lat, lon, settlement station, timezone)
    "KXHIGHNY": ("New York", 40.78, -73.97, "KNYC", "America/New_York"),
    "KXHIGHCHI": ("Chicago", 41.786, -87.752, "KMDW", "America/Chicago"),
    "KXHIGHMIA": ("Miami", 25.79, -80.29, "KMIA", "America/New_York"),
    "KXHIGHAUS": ("Austin", 30.19, -97.67, "KAUS", "America/Chicago"),
    "KXHIGHDEN": ("Denver", 39.86, -104.67, "KDEN", "America/Denver"),
    "KXHIGHLAX": ("LA", 33.94, -118.41, "KLAX", "America/Los_Angeles"),
    "KXHIGHPHIL": ("Philadelphia", 39.87, -75.24, "KPHL", "America/New_York"),
}
MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless", "gem_seamless"]
B = "https://api.elections.kalshi.com/trade-api/v2"
FIRST, LAST = date(2026, 10, 19), date(2026, 12, 15)

def get(url, **q):
    for i in range(5):
        try:
            time.sleep(0.12)
            with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(q)}", timeout=60) as r:
                return json.load(r)
        except Exception as e:
            err = e
            time.sleep(2 ** i)
    sys.exit(f"gave up on {url}: {err}")  # a partial test would give a misleading score

def bounds(m):
    """Temperature interval (on the continuous scale) where the market resolves yes."""
    t = m["strike_type"]
    if t == "greater":
        return m["floor_strike"] + 0.5, math.inf
    if t == "less":
        return -math.inf, m["cap_strike"] - 0.5
    assert t == "between", t
    return m["floor_strike"] - 0.5, m["cap_strike"] + 0.5

def prob(lo, hi, mu, sd):
    cdf = lambda x: 0.5 * (1 + math.erf((x - mu) / (sd * math.sqrt(2))))
    return cdf(hi) - cdf(lo)

def fee(cost):  # dollars, taker
    return math.ceil(round(7 * cost * (1 - cost), 9)) / 100

assert abs(sum(prob(*bounds(m), 50, 3) for m in [
    {"strike_type": "less", "cap_strike": 46}, {"strike_type": "between", "floor_strike": 46, "cap_strike": 47},
    {"strike_type": "greater", "floor_strike": 47}]) - 1) < 1e-9
assert fee(0.50) == 0.02 and fee(0.90) == 0.01

events, misread, checked, brier_model, brier_market = [], 0, 0, [], []
for series, (name, lat, lon, station, tz) in CITIES.items():
    f = get("https://previous-runs-api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon,
            hourly="temperature_2m_previous_day1", models=",".join(MODELS), temperature_unit="fahrenheit",
            timezone=tz, start_date=str(FIRST - timedelta(days=75)), end_date=str(LAST))["hourly"]
    highs = {}
    for model in MODELS:
        days = {}
        for t, v in zip(f["time"], f[f"temperature_2m_previous_day1_{model}"]):
            if v is not None:
                days.setdefault(t[:10], []).append(v)
        for d, vs in days.items():
            if len(vs) >= 20:
                highs.setdefault(d, []).append(max(vs))
    fc = {d: statistics.mean(v) for d, v in highs.items() if len(v) >= 3}
    actual = {r["valid"]: r["high"] for r in get("https://mesonet.agron.iastate.edu/json/cli.py",
              station=station, year=2026)["results"] if isinstance(r["high"], (int, float))}
    ms, cursor = [], None
    while True:
        r = get(f"{B}/markets", series_ticker=series, status="settled", limit=1000,
                min_close_ts=int(datetime(2026, 10, 18).timestamp()), **({"cursor": cursor} if cursor else {}))
        ms += r["markets"]
        cursor = r.get("cursor")
        if not cursor or not r["markets"]:
            break
    by_day = {}
    for m in ms:
        d = datetime.strptime(m["ticker"].split("-")[1], "%y%b%d").date()
        if FIRST <= d <= LAST and m.get("result") in ("yes", "no"):
            by_day.setdefault(d, []).append(m)
    for d, mk in sorted(by_day.items()):
        # calibrate only on days whose official high was published before 9am on d
        past = [str(d - timedelta(days=k)) for k in range(2, 62)]
        res = [actual[x] - fc[x] for x in past if x in actual and x in fc]
        if str(d) not in fc or len(res) < 30:
            continue
        mu, sd = fc[str(d)] + statistics.mean(res), max(statistics.stdev(res), 1.5)
        t9 = int(datetime(d.year, d.month, d.day, 9, tzinfo=ZoneInfo(tz)).timestamp())
        c = get(f"{B}/markets/candlesticks", market_tickers=",".join(m["ticker"] for m in mk),
                start_ts=t9 - 6 * 3600, end_ts=t9, period_interval=60)
        quotes = {x.get("market_ticker") or x.get("ticker"): x["candlesticks"] for x in c["markets"]}
        best = None
        for m in mk:
            lo, hi = bounds(m)
            if (m.get("expiration_value") or "").replace(".", "", 1).lstrip("-").isdigit():
                checked += 1
                misread += (lo < float(m["expiration_value"]) < hi) != (m["result"] == "yes")
            cs = [x for x in quotes.get(m["ticker"]) or [] if x["end_period_ts"] <= t9]
            if not cs:
                continue
            bid = float((cs[-1].get("yes_bid") or {}).get("close_dollars") or 0)
            ask = float((cs[-1].get("yes_ask") or {}).get("close_dollars") or 1)
            p, yes = prob(lo, hi, mu, sd), m["result"] == "yes"
            if 0 < bid < ask < 1:
                brier_model.append((p - yes) ** 2)
                brier_market.append(((bid + ask) / 2 - yes) ** 2)
            for side, cost, win, ok in (("yes", ask, p, yes), ("no", round(1 - bid, 4), 1 - p, not yes)):
                if not 0 < cost < 1:
                    continue
                edge = win - cost - fee(cost)
                if best is None or edge > best["edge"]:
                    best = {"edge": edge, "city": name, "day": str(d), "ticker": m["ticker"], "side": side,
                            "cost": cost, "won": ok, "net": ok - cost - fee(cost)}
        if best:
            events.append(best)
    print(f"{name}: done, {sum(e['city'] == name for e in events)} city-days", flush=True)

def line(label, rs):
    if not rs:
        return print(f"{label}: no trades")
    won, net, cost = sum(r["won"] for r in rs), sum(r["net"] for r in rs), sum(r["cost"] for r in rs)
    print(f"{label}: {len(rs)} trades, {won} won, {len(rs)-won} lost, avg price {100*cost/len(rs):.0f}c, "
          f"net {net:+.2f} dollars at 1 contract each, {100*net/cost:+.1f}% of money used")

print(f"\nanswers read wrong: {misread} of {checked}")
if brier_model:
    print(f"forecast error {statistics.mean(brier_model):.4f} vs Kalshi price error {statistics.mean(brier_market):.4f} "
          f"(lower is better, {len(brier_model)} contracts)")
for th in (0.05, 0.10, 0.15):
    line(f"buy when {th*100:.0f}c+ too cheap", [e for e in events if e["edge"] >= th])
ten = [e for e in events if e["edge"] >= 0.10]
for name, *_ in CITIES.values():
    line(f"  {name} (10c)", [e for e in ten if e["city"] == name])
json.dump(events, open(__file__.replace("weather.py", "weather-rows.json"), "w"), indent=1)
