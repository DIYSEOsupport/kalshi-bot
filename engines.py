from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json, math, time
from zoneinfo import ZoneInfo
import requests
from politics import scan_politics as _spol
from pro_scanner import KALSHI_URL, ODDS_BASE, SHARP_BOOKS, SPORTS, TEAM_CODES, devig, quarter_kelly
EST = ZoneInfo("America/New_York")
NWS_BASE = "https://api.weather." + "gov/points/"
POLY_EV = "https://gamma-api.polymarket." + "com/events"
HEADERS = {"User-Agent": "KalshiDealFinder/2.0"}
NWS_CITIES = {
  "Miami": (["KXHIGHMIA"], 25.7617, -80.1918),
  "Orlando": (["KXHIGHTORL"], 28.5383, -81.3792),
  "NYC": (["KXHIGHNY"], 40.7831, -73.9712),
  "Chicago": (["KXHIGHCHI"], 41.8781, -87.6298),
  "LA": (["KXHIGHLAX"], 34.0522, -118.2437),
  "Atlanta": (["KXHIGHTATL"], 33.7490, -84.3880),
  "Boston": (["KXHIGHTBOS"], 42.3601, -71.0589),
  "Washington DC": (["KXHIGHTDC"], 38.9072, -77.0369),
  "Denver": (["KXHIGHDEN"], 39.7392, -104.9903),
  "Dallas": (["KXHIGHTDAL"], 32.7767, -96.7970),
  "Houston": (["KXHIGHHOU", "KXHIGHTHOU"], 29.7604, -95.3698),
  "Austin": (["KXHIGHAUS"], 30.2672, -97.7431),
  "Las Vegas": (["KXHIGHTLV"], 36.1699, -115.1398),
  "Phoenix": (["KXHIGHTPHX"], 33.4484, -112.0740),
  "Philadelphia": (["KXHIGHPHIL"], 39.9526, -75.1652),
  "Seattle": (["KXHIGHTSEA"], 47.6062, -122.3321),
  "San Francisco": (["KXHIGHTSFO"], 37.7749, -122.4194),
  "Minneapolis": (["KXHIGHTMIN"], 44.9778, -93.2650),
  "New Orleans": (["KXHIGHTNOLA"], 29.9511, -90.0715),
}
def evaluate_offer(fp, km, min_edge, is_yes=True, allow_maker=True):
  ask_s = km.get("yes_ask_dollars") if is_yes else km.get("no_ask_dollars")
  bid_s = km.get("yes_bid_dollars") if is_yes else km.get("no_bid_dollars")
  if not ask_s or not bid_s: return None
  ask, bid = float(ask_s), float(bid_s)
  if ask <= 0.02 or ask >= 0.98 or round((ask - bid) * 100, 1) > 8.0: return None
  taker_eff = ask + 0.07 * ask * (1.0 - ask)
  taker_edge = round((fp - taker_eff) * 100, 2)
  maker_px = round(min(bid + 0.01, ask - 0.01), 2)
  maker_edge = round((fp - maker_px) * 100, 2) if (allow_maker and maker_px > bid) else -99.0
  if taker_edge >= min_edge: return ("Buy Now", ask, taker_eff, taker_edge)
  if maker_edge >= min_edge: return ("Limit Order", maker_px, maker_px, maker_edge)
  return ("Watch", ask, taker_eff, max(taker_edge, maker_edge))

def scan_politics(bankroll=35.0, min_edge=3.0): return _spol(bankroll, min_edge, evaluate_offer)
def _poly_sports():
  def pg(off):
    try:
      r = None
      for _ in range(3):
        try:
          r = requests.get(POLY_EV.replace("/events", "/markets"), params={"active": "true", "closed": "false", "sports_market_types": "moneyline", "limit": 300, "offset": off, "order": "volume24hr", "ascending": "false"}, timeout=8)
          if r and r.status_code == 200: break
        except Exception: time.sleep(0.4)
      return r.json() if r and r.status_code == 200 else []
    except Exception: return []
  with ThreadPoolExecutor(max_workers=2) as ex: data = sum(ex.map(pg, (0, 300)), [])
  out = []
  for m in data:
    try:
      nms, pxs = json.loads(m.get("outcomes", "[]")), [float(x) for x in json.loads(m.get("outcomePrices", "[]"))]
    except Exception: continue
    if len(nms) == 2 and len(pxs) == 2 and 0.03 < pxs[0] < 0.97 and nms[0] != "Yes":
      out.append((m.get("gameStartTime") or m.get("endDate") or "", nms[1], nms[0], pxs[1], pxs[0]))
  return out
def scan_sports(key, br, min_edge):
  now_u, cut_u, rows, seen = datetime.now(timezone.utc), datetime.now(timezone.utc) + timedelta(days=7), [], set()
  def fetch_sp(item):
    sp_name, (sp_slug, win_s, _) = item
    r = requests.get(f"{ODDS_BASE}/{sp_slug}/odds", params={"apiKey": key, "regions": "us,eu", "markets": "h2h", "oddsFormat": "american"}, timeout=6) if key else None
    kr = requests.get(KALSHI_URL, params={"status": "open", "series_ticker": win_s, "limit": 150}, timeout=6)
    kms = kr.json().get("markets", []) if kr.status_code == 200 else []
    games = []
    if r is not None and r.status_code == 200:
      for g in r.json():
        hm, aw = g["home_team"], g["away_team"]
        pool = [b for b in g.get("bookmakers", []) if b["key"] in SHARP_BOOKS] or g.get("bookmakers", [])
        h2h = {bk["key"]: devig({o["name"]:o["price"] for o in mk["outcomes"]}[hm], {o["name"]:o["price"] for o in mk["outcomes"]}[aw]) for bk in pool for mk in bk.get("markets", []) if mk["key"] == "h2h" and hm in {o["name"] for o in mk["outcomes"]}}
        if h2h: games.append((g.get("commence_time",""), hm, aw, sum(x[0] for x in h2h.values())/len(h2h), sum(x[1] for x in h2h.values())/len(h2h)))
    else: games = _poly_sports()
    return games, kms
  with ThreadPoolExecutor(max_workers=3) as ex: batches = list(ex.map(fetch_sp, SPORTS.items()))
  for games, km_list in batches:
    for ts, hm, aw, fp_h, fp_a in games:
      try: ct = datetime.fromisoformat(ts.replace("Z", "+00:00"))
      except Exception: ct = now_u + timedelta(hours=12)
      if not (now_u - timedelta(hours=2) <= ct <= cut_u): continue
      hc = next((v for k, v in TEAM_CODES.items() if hm.lower() in k.lower() or k.lower().endswith(hm.lower())), "")
      ac = next((v for k, v in TEAM_CODES.items() if aw.lower() in k.lower() or k.lower().endswith(aw.lower())), "")
      if not (hc and ac): continue
      t_str = ct.astimezone(EST).strftime("%a %I:%M %p")
      for km in km_list:
        tkr = km.get("ticker", "")
        if not (hc in tkr and ac in tkr): continue
        for tm, tc, fp in ((hm, hc, fp_h), (aw, ac, fp_a)):
          pk = f"{tm} ({aw} @ {hm})"
          if tkr.endswith(f"-{tc}") and pk not in seen:
            res = evaluate_offer(fp, km, min_edge, True)
            if res:
              act, opx, eff, edge = res
              qty, risk = quarter_kelly(fp, eff, br)
              seen.add(pk)
              rows.append({"Action": act, "Time (EST)": t_str, "Pick": pk, "_fair_c": round(fp*100), "_order_c": round(opx*100), "_edge": edge, "_qty": qty, "_risk": risk, "_eff": eff, "_matchup": f"{aw} at {hm}", "_side": tm, "Bet Size": f"Buy {qty} (${risk:.2f})"})
  return sorted(rows, key=lambda x: x["_edge"], reverse=True)
def scan_weather(br, min_edge):
  def fetch_city(item):
    city, (stks, lat, lon) = item
    pt = requests.get(f"{NWS_BASE}{lat},{lon}", headers=HEADERS, timeout=5)
    if pt.status_code != 200: return []
    fc = requests.get(pt.json()["properties"]["forecastHourly"], headers=HEADERS, timeout=5)
    if fc.status_code != 200: return []
    by_day = {}
    for p in fc.json()["properties"]["periods"]:
      d = p["startTime"][:10]
      by_day[d] = max(by_day.get(d, -99), p["temperature"])
    out = []
    for stkr in stks:
      kr = requests.get(KALSHI_URL, params={"status": "open", "series_ticker": stkr, "limit": 50}, timeout=5)
      for km in (kr.json().get("markets", []) if kr.status_code == 200 else []):
        exp = (km.get("close_time") or "")[:10]
        if exp not in by_day: continue
        hi, stype, fl, cp = by_day[exp], km.get("strike_type"), km.get("floor_strike"), km.get("cap_strike")
        cdf = lambda x: 0.5 * (1.0 + math.erf((x - hi) / (2.5 * 1.4142)))
        fp = (1.0 - cdf(fl + 0.5)) if (stype == "greater" and fl is not None) else (cdf(cp - 0.5) if (stype == "less" and cp is not None) else ((cdf(cp + 0.5) - cdf(fl - 0.5)) if (stype == "between" and fl is not None and cp is not None) else None))
        if fp is None: continue
        res = evaluate_offer(fp, km, min_edge, True)
        if res:
          act, opx, eff, edge = res
          qty, risk = quarter_kelly(fp, eff, br)
          out.append({"Action": act, "City": city, "NWS High": f"NWS {hi}°F", "Contract": km.get("title", ""), "_fair_c": round(fp*100), "_order_c": round(opx*100), "_edge": edge, "_qty": qty, "_risk": risk, "_eff": eff, "_matchup": f"{city} High Temp", "_side": km.get("yes_sub_title") or "Yes", "Bet Size": f"Buy {qty} (${risk:.2f})"})
    return out
  with ThreadPoolExecutor(max_workers=4) as ex: all_r = sum(ex.map(fetch_city, NWS_CITIES.items()), [])
  seen, dedup = set(), []
  for r in sorted(all_r, key=lambda x: x["_edge"], reverse=True):
    if r["Contract"] not in seen: seen.add(r["Contract"]); dedup.append(r)
  return dedup
