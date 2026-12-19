from concurrent.futures import ThreadPoolExecutor
import json, re, requests
import time
def _pget(u, p):
  for _ in range(3):
    try:
      r = requests.get(u, params=p, timeout=8)
      if r.status_code == 200: return r.json()
    except Exception: time.sleep(0.4)
  return []
from pro_scanner import KALSHI_URL, quarter_kelly
STOP = {"will","the","be","in","of","to","a","for","on","by","at","as","is","or","and","next","who","what","which","party","win","become","united","states","before","after"}
US_FP = {"us","usa","american","america","trump","vance","rubio","desantis","newsom","harris","aoc","democrat","democratic","republican","gop","senate","house","congress","scotus","supreme","fed","federal","tariff","china","russia","ukraine","iran","israel","gaza","iran","hamas","hezbollah","lebanon","syria","yemen","houthi","saudi","netanyahu","palestine","middle","east","tehran","jerusalem","idf","qatar","iraq","nato","greenland","venezuela","taiwan","governor","cabinet","white","pentagon","military","sanction","texas","florida","california","york","ohio","pennsylvania","georgia","michigan","wisconsin","arizona","nevada","carolina","virginia","dnc","rnc","u.s","u.s."}
NON_US = {"serbia","serbian","goa","manipur","assembly","kerala","punjab","tamil","brazil","uk","britain","british","korea","korean","seoul","france","french","macron","germany","german","colombia","seychelles","india","japan","japanese","australia","spain","italy","poland","hungary","turkey","argentina","peru","chile","parliament","bundestag"}
def _tok(t): return {w[:5] for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2} - STOP
def _is_us(t):
  w = set(re.findall(r"[a-z0-9]+", t.lower()))
  return bool(w & US_FP) and not bool(w & NON_US)
def scan_politics(bankroll=35.0, min_edge=3.0, eval_fn=None):
  pm_u, pm_list = "https://gamma-api.polymarket." + "com/events", []
  with ThreadPoolExecutor(max_workers=3) as ex:
    p_res = list(ex.map(lambda t: _pget(pm_u, {"active":"true","closed":"false","tag_slug":t,"limit":250,"order":"volume24hr","ascending":"false"}), ("politics","elections","geopolitics")))
    s_res = list(ex.map(lambda c: requests.get(KALSHI_URL.replace("/markets","/series"), params={"category":c}, timeout=6).json().get("series",[]), ("Politics","Elections","World")))
  for pev in sum(p_res, []):
    for m in pev.get("markets", []):
      if float(m.get("volume24hr") or 0) < 25: continue
      try: px = float(json.loads(m.get("outcomePrices", "[]"))[0])
      except Exception: continue
      txt = f"{pev.get('title','')} {m.get('question','')} {m.get('groupItemTitle','')}"
      if 0.04 <= px <= 0.96 and _is_us(txt) and len(_tok(txt)) >= 2: pm_list.append((_tok(txt), px))
  k_series = [(s.get("ticker"), _tok(s.get("title",""))) for s in sum(s_res, []) if _is_us(s.get("title","")) and len(_tok(s.get("title",""))) >= 2]
  matched = [tkr for tkr, stk in k_series if any(len(stk & ptk) >= 2 and len(stk & ptk)/min(len(stk),len(ptk)) >= 0.55 for ptk, _ in pm_list)][:120]
  def fetch_m(tkr):
    r = requests.get(KALSHI_URL, params={"status":"open","series_ticker":tkr,"limit":100}, timeout=5)
    return tkr, (r.json().get("markets", []) if r.status_code == 200 else [])
  with ThreadPoolExecutor(max_workers=4) as ex: m_batches = list(ex.map(fetch_m, matched))
  rows, seen = [], set()
  for tkr, kms in m_batches:
    for km in kms:
      opt, ev_t = km.get("yes_sub_title") or "Yes", km.get("title", "")
      full_q = f"{ev_t} {opt if opt != 'Yes' else ''}"
      ktk = _tok(full_q)
      req = _tok(opt) if opt not in ("Yes", "No", "Before Jan 1, 2027", "Before Jan 1, 2028") else set()
      nums = set(re.findall(r"\b\d+%?", full_q)) - {"2026", "2027", "2028", "1"}
      best = max(((len(ktk & ptk)/min(len(ktk),len(ptk)) if len(ktk & ptk) >= 3 and req <= ptk and nums <= ptk else 0, ppx) for ptk, ppx in pm_list), default=(0, 0))
      if best[0] < 0.65: continue
      for is_yes, fp in ((True, best[1]), (False, 1.0 - best[1])):
        res = eval_fn(fp, km, min_edge, is_yes=is_yes)
        if not res: continue
        act, opx, eff, edge = res
        qty, risk = quarter_kelly(fp, eff, bankroll)
        side = opt if is_yes else (f"No ({opt})" if opt != "Yes" else "No")
        uid = (ev_t, side)
        if uid in seen: continue
        seen.add(uid)
        rows.append({"_stkr":tkr,"Action":act,"Event":f"{ev_t} → {side}","Poly Odds":f"Poly {round(fp*100)}¢","_fair_c":round(fp*100),"_order_c":round(opx*100),"_edge":edge,"_qty":qty,"_risk":risk,"_eff":eff,"_matchup":ev_t,"_side":side,"Bet Size":f"Buy {qty} (${risk:.2f})"})
  return sorted(rows, key=lambda x: x["_edge"], reverse=True)[:80]
