import csv
from datetime import datetime, timezone
import os
import requests

ODDS_KEY = os.getenv("ODDS_API_KEY", "")
BANKROLL = float(os.getenv("KALSHI_BANKROLL", "500.0"))
MIN_EDGE_PCT = 0.5
MAX_SPREAD_CENTS = 5.0
MIN_LIQUIDITY = 5

KALSHI_URL = "https://api.elections." + "kalshi.com" + "/trade-api/v2/markets"
ODDS_BASE = "https://api.the-odds-api." + "com/v4/sports"
SHARP_BOOKS = {"pinnacle", "circa", "lowvig", "betonlineag", "bookmaker"}

SPORTS = {
    "NBA": ("basketball_nba", "KXNBAGAME", "KXNBATOTAL"),
    "NHL": ("icehockey_nhl", "KXNHLGAME", "KXNHLTOTAL"),
    "NFL": ("americanfootball_nfl", "KXNFLGAME", "KXNFLTOTAL"),
}

TEAM_CODES = {
    # NBA
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR", "Utah Jazz": "UTA", "Washington Wizards": "WAS",
    # NHL
    "Anaheim Ducks": "ANA", "Utah Hockey Club": "UTA", "Boston Bruins": "BOS",
    "Buffalo Sabres": "BUF", "Calgary Flames": "CGY", "Carolina Hurricanes": "CAR",
    "Chicago Blackhawks": "CHI", "Colorado Avalanche": "COL", "Columbus Blue Jackets": "CBJ",
    "Dallas Stars": "DAL", "Detroit Red Wings": "DET", "Edmonton Oilers": "EDM",
    "Florida Panthers": "FLA", "Los Angeles Kings": "LA", "Minnesota Wild": "MIN",
    "Montreal Canadiens": "MTL", "Nashville Predators": "NSH", "New Jersey Devils": "NJ",
    "New York Islanders": "NYI", "New York Rangers": "NYR", "Ottawa Senators": "OTT",
    "Philadelphia Flyers": "PHI", "Pittsburgh Penguins": "PIT", "San Jose Sharks": "SJ",
    "Seattle Kraken": "SEA", "St Louis Blues": "STL", "Tampa Bay Lightning": "TB",
    "Toronto Maple Leafs": "TOR", "Vancouver Canucks": "VAN", "Vegas Golden Knights": "VGK",
    "Washington Capitals": "WSH", "Winnipeg Jets": "WPG",
    # NFL
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL",
    "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
    "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL",
    "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC",
    "Los Angeles Rams": "LAR", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN",
    "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT",
    "San Francisco 49ers": "SF", "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB",
    "Tennessee Titans": "TEN", "Washington Commanders": "WAS",
}

def devig(o1, o2):
  p1 = abs(o1) / (abs(o1) + 100) if o1 < 0 else 100 / (o1 + 100)
  p2 = abs(o2) / (abs(o2) + 100) if o2 < 0 else 100 / (o2 + 100)
  return p1 / (p1 + p2), p2 / (p1 + p2)

def quarter_kelly(fair_p, cost, bankroll):
  if cost <= 0 or cost >= 1 or fair_p <= cost:
    return 0, 0.0
  b = (1.0 - cost) / cost
  fk = ((fair_p * b) - (1.0 - fair_p)) / b
  stake = bankroll * min(max(fk * 0.35, 0.0), 0.05)
  qty = max(1, int(stake // cost)) if (fair_p > cost and cost <= bankroll * 0.15) else 0
  return qty, round(qty * cost, 2)

def eval_market(fair_p, km):
  ask_s, bid_s = km.get("yes_ask_dollars"), km.get("yes_bid_dollars")
  ask_sz = km.get("yes_ask_size", 0) or 0
  if not ask_s or not bid_s:
    return None
  ask, bid = float(ask_s), float(bid_s)
  sprd = round((ask - bid) * 100, 1)
  if ask <= 0.02 or ask >= 0.98 or sprd > MAX_SPREAD_CENTS:
    return None
  t_cost = ask + (0.07 * ask * (1.0 - ask))
  t_edge = (fair_p - t_cost) * 100
  m_px = round(min(bid + 0.01, ask - 0.01), 2)
  m_edge = (fair_p - m_px) * 100 if m_px > bid else -99.0
  if t_edge >= MIN_EDGE_PCT and ask_sz >= MIN_LIQUIDITY:
    return ("TAKER", ask, t_cost, round(t_edge, 2), sprd, ask_sz)
  if m_edge >= MIN_EDGE_PCT:
    return ("MAKER", m_px, m_px, round(m_edge, 2), sprd, ask_sz)
  return ("WATCH", m_px, m_px, round(max(t_edge, m_edge), 2), sprd, ask_sz)

def consensus(game, mkt_key, pt=None):
  books = game.get("bookmakers", [])
  pool = [b for b in books if b["key"] in SHARP_BOOKS] or books
  probs = {}
  for b in pool:
    for m in b.get("markets", []):
      if m["key"] != mkt_key or len(m["outcomes"]) != 2:
        continue
      o1, o2 = m["outcomes"][0], m["outcomes"][1]
      if pt is not None and o1.get("point") != pt:
        continue
      p1, p2 = devig(o1["price"], o2["price"])
      probs.setdefault(o1["name"], []).append(p1)
      probs.setdefault(o2["name"], []).append(p2)
  return {k: sum(v) / len(v) for k, v in probs.items()}

def scan():
  if not ODDS_KEY:
    print("ERROR: Set ODDS_API_KEY first.")
    return
  now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
  print(f"=== Kalshi Exact-Match Pro Scan ({now}) | Bankroll: ${BANKROLL:.2f} ===\n")
  signals, watch = [], []

  for sport, (o_sport, win_s, tot_s) in SPORTS.items():
    k_win = requests.get(KALSHI_URL, params={"status": "open", "series_ticker": win_s, "limit": 100}, timeout=10).json().get("markets", [])
    k_tot = requests.get(KALSHI_URL, params={"status": "open", "series_ticker": tot_s, "limit": 100}, timeout=10).json().get("markets", [])
    games = requests.get(f"{ODDS_BASE}/{o_sport}/odds", params={"apiKey": ODDS_KEY, "regions": "us,eu", "markets": "h2h,totals", "oddsFormat": "american"}, timeout=10).json()
    if not isinstance(games, list):
      continue
    print(f"[{sport}] Matched {len(games)} games vs {len(k_win)} winner & {len(k_tot)} total mkts")

    for g in games:
      hc = TEAM_CODES.get(g["home_team"], "")
      ac = TEAM_CODES.get(g["away_team"], "")
      if not hc or not ac:
        continue

      # 1. Exact Winner Match (ticker ends with -TEAMCODE and contains both teams)
      h2h = consensus(g, "h2h")
      for team, fp in h2h.items():
        tc = TEAM_CODES.get(team, "")
        for km in k_win:
          tkr = km.get("ticker", "")
          if tkr.endswith(f"-{tc}") and hc in tkr and ac in tkr:
            res = eval_market(fp, km)
            if res:
              mode, px, cost, edge, sprd, sz = res
              qty, risk = quarter_kelly(fp, cost, BANKROLL)
              row = (edge, f"[{sport}][{mode}] {tkr} ({km['title']}) | Fair: {fp*100:.1f}% vs Cost: ${cost:.3f} | Edge: {edge:+.2f}% | Buy {qty} (${risk})")
              (signals if mode != "WATCH" else watch).append(row)

      # 2. Exact Total Match (ticker contains both teams + point threshold)
      for b in g.get("bookmakers", [])[:1]:
        for m in b.get("markets", []):
          if m["key"] == "totals" and m["outcomes"]:
            pt = m["outcomes"][0].get("point")
            tf = consensus(g, "totals", pt=pt)
            if "Over" in tf:
              fp = tf["Over"]
              for km in k_tot:
                tkr = km.get("ticker", "")
                if hc in tkr and ac in tkr and str(pt) in km.get("title", ""):
                  res = eval_market(fp, km)
                  if res:
                    mode, px, cost, edge, sprd, sz = res
                    qty, risk = quarter_kelly(fp, cost, BANKROLL)
                    row = (edge, f"[{sport}][{mode}] {tkr} ({km['title']}) | Fair: {fp*100:.1f}% vs Cost: ${cost:.3f} | Edge: {edge:+.2f}% | Buy {qty} (${risk})")
                    (signals if mode != "WATCH" else watch).append(row)

  print("\n=== ACTIONABLE +EV SIGNALS ===")
  if signals:
    for _, line in sorted(signals, reverse=True):
      print(" ", line)
  else:
    print("  None above +0.50% right now.")

  print("\n=== TOP 5 CLOSEST WATCHLIST LINES ===")
  for _, line in sorted(watch, reverse=True)[:5]:
    print(" ", line)

if __name__ == "__main__":
  scan()
