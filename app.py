from concurrent.futures import ThreadPoolExecutor
import csv, os
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st
from brand import apply_brand
from engines import scan_politics, scan_sports, scan_weather

st.set_page_config(page_title="Diana's Deal Desk", layout="wide")
EST = ZoneInfo("America/New_York")
st.title("Diana's Deal Desk")
apply_brand()
st.markdown("<div class='key-bar'><b>Welcome, Diana.</b> &nbsp;|&nbsp; <b>Color Key:</b> 🟢 <b>Buy</b> Instant fill at asking price &nbsp; 🟡 <b>Limit</b> Zero-fee bid 1¢ above best offer &nbsp; ⚪ <b>Watch</b> Below discount target</div>", unsafe_allow_html=True)
with st.sidebar:
  st.header("Diana's Settings")
  api_key = st.text_input("Odds API Key", value=os.getenv("ODDS_API_KEY", ""), type="password")
  bankroll = st.number_input("Diana's Budget ($)", min_value=5.0, value=35.0, step=5.0)
  min_edge = st.slider("Min Discount / Edge (%)", 0.5, 5.0, 1.0, 0.25)
  st.divider()
  st.caption(f"Local Time: {datetime.now(EST).strftime('%I:%M %p EST')}")

@st.cache_data(ttl=180, show_spinner=False)
def get_wx(br, me): return scan_weather(br, me)
@st.cache_data(ttl=180, show_spinner=False)
def get_po(br, me): return scan_politics(br, me)
@st.cache_data(ttl=180, show_spinner=False)
def get_sp(k, br, me): return scan_sports(k, br, me)
def save_trade(cat, pick, fair_c, order_c, edge, qty, risk):
  fname, exists = "my_trades.csv", os.path.isfile("my_trades.csv")
  with open(fname, "a", newline="") as f:
    w = csv.writer(f)
    if not exists: w.writerow(["Date", "Category", "Pick", "Fair ¢", "Paid ¢", "Edge %", "Shares", "Cost ($)", "Result"])
    w.writerow([datetime.now(EST).strftime("%b %d %I:%M %p"), cat, pick, fair_c, order_c, edge, qty, risk, "Pending"])

@st.dialog("Deal Guide & Profit Calculator")
def show_deal_popup(d, br):
  st.markdown(f"### {d['pick']}")
  st.markdown(f"**Why Diana has an edge:** Benchmark odds price this at **{d['fair_c']}¢**, while Kalshi is **{d['order_c']}¢** (**+{d['edge']:.1f}%** net discount).")
  st.markdown(f"**How to buy on Kalshi:** Search **{d['matchup']}** → Pick **{d['side']}** → {d['act']} **{d['order_c']}¢**.")
  st.divider()
  max_sh = max(25, int(br // max(d["eff"], 0.05)))
  sh = st.slider("Simulate Shares", 1, max_sh, max(1, d["qty"]))
  cost = round(sh * d["eff"], 2)
  c1, c2, c3 = st.columns(3)
  c1.metric("Total Cost", f"${cost:.2f}"); c2.metric("Win Profit", f"+${sh - cost:.2f}"); c3.metric("Max Loss", f"-${cost:.2f}")
def apply_filters(rows, q, act_f, sort_by):
  out = list(rows or [])
  if act_f == "Actionable Only": out = [r for r in out if r["Action"] in ("Buy Now", "Limit Order") and r["_qty"] > 0]
  elif act_f != "All (incl. Watch)": out = [r for r in out if r["Action"] == act_f]
  if q.strip(): out = [r for r in out if q.lower() in str(r).lower()]
  key_map = {"Highest Edge": "_edge", "Lowest Price": "_order_c", "Largest Bet": "_risk"}
  return sorted(out, key=lambda r: r[key_map[sort_by]], reverse=(sort_by != "Lowest Price"))

def render_deals_tab(rows, sub_col, label_col, category_name, key_prefix):
  if not rows: st.info(f"No matching {category_name} deals right now."); return
  h1, h2, h3, h4, h5 = st.columns([0.85, 3.8, 0.55, 1.25, 0.45])
  h1.caption("**Type**"); h2.caption("**Deal Summary**"); h3.caption("**Calc**"); h4.caption("**Bet**"); h5.caption("**Save**")
  for idx, r in enumerate(rows[:100]):
    badge = "🟢 Buy" if "Buy" in r["Action"] else ("🟡 Limit" if "Limit" in r["Action"] else "⚪ Watch")
    short_pick = r[label_col].replace("Will the maximum temperature be ", "").replace(" on ", " | ").replace("?", "")
    pick_lbl = f"{r['City']}: {short_pick}" if "City" in r and r["City"] not in short_pick else short_pick
    qty, risk = int(r["_qty"]), float(r["_risk"])
    c1, c2, c3, c4, c5 = st.columns([0.85, 3.8, 0.55, 1.25, 0.45])
    c1.markdown(f"**{badge}**"); c2.markdown(f"**{pick_lbl}** ({r[sub_col]} | Worth {r['_fair_c']}¢ vs {r['_order_c']}¢)")
    if c3.button("💡", key=f"pop_{key_prefix}_{idx}"):
      show_deal_popup({"pick": pick_lbl, "fair_c": r["_fair_c"], "order_c": r["_order_c"], "edge": r["_edge"], "qty": qty, "eff": r["_eff"], "matchup": r.get("_stkr") or r.get("_matchup") or pick_lbl, "side": r.get("_side") or "Yes", "act": "**Buy Now** at" if "Buy" in r["Action"] else "set a **Limit Order** at"}, bankroll)
    c4.write(f"Buy {qty} (${risk:.2f})")
    if c5.button("💾", key=f"sv_{key_prefix}_{idx}"):
      save_trade(category_name, short_pick, r["_fair_c"], r["_order_c"], r["_edge"], qty, risk); st.toast("Saved!")
with st.container(border=True):
  st.caption("**SELECT MARKETS TO SCAN**")
  c1, c2, c3, c4, c5 = st.columns([1.0, 1.0, 1.0, 1.15, 1.65], vertical_alignment="center")
  chk_sp, chk_wx, chk_po, chk_lg = c1.checkbox("🏀 Sports", True), c2.checkbox("☀️ Weather", True), c3.checkbox("🏛️ Politics", True), c4.checkbox("📒 Trade Log", False)
  run_btn = c5.button("🔍 Scan Checked", type="primary", width="stretch")

if run_btn:
  picked = [l for on, l in ((chk_sp, "Sports"), (chk_wx, "Weather"), (chk_po, "Politics")) if on]
  if not picked: st.warning("Select Sports, Weather, or Politics above.")
  else:
    if chk_sp and not api_key: st.warning("Add Odds API Key in sidebar to scan Sports.")
    with st.spinner(f"Scanning {', '.join(picked)} in parallel..."):
      with ThreadPoolExecutor(max_workers=3) as ex:
        f_wx = ex.submit(get_wx, bankroll, min_edge) if chk_wx else None
        f_po = ex.submit(get_po, bankroll, min_edge) if chk_po else None
        f_sp = ex.submit(get_sp, api_key, bankroll, min_edge) if (chk_sp and api_key) else None
        if f_wx: st.session_state["wx_rows"] = f_wx.result()
        if f_po: st.session_state["pol_rows"] = f_po.result()
        if f_sp: st.session_state["sp_rows"] = f_sp.result()
f1, f2, f3 = st.columns([2.2, 1.3, 1.2])
q_txt = f1.text_input("Filter Deals", placeholder="Search team, city, candidate, or ticker...")
act_f = f2.selectbox("Show Orders", ["Actionable Only", "Buy Now", "Limit Order", "All (incl. Watch)"])
sort_by = f3.selectbox("Sort By", ["Highest Edge", "Lowest Price", "Largest Bet"])
sp_raw = st.session_state.get("sp_rows") or []
sp_r = apply_filters(sp_raw, q_txt, act_f, sort_by) or (apply_filters(sp_raw, q_txt, "All (incl. Watch)", sort_by)[:10] if act_f == "Actionable Only" else [])
wx_r = apply_filters(st.session_state.get("wx_rows"), q_txt, act_f, sort_by)
po_r = apply_filters(st.session_state.get("pol_rows"), q_txt, act_f, sort_by)
comb = sp_r + wx_r + po_r
act_cnt = sum(1 for r in comb if r["Action"] in ("Buy Now", "Limit Order"))
top_e = f"+{max(r['_edge'] for r in comb):.1f}%" if comb else "—"
t_rows = list(csv.DictReader(open("my_trades.csv"))) if os.path.isfile("my_trades.csv") else []
open_cnt = sum(1 for r in t_rows if r.get("Result") == "Pending")
k1, k2, k3, k4 = st.columns(4)
k1.metric("Actionable Deals", act_cnt); k2.metric("Best Discount", top_e); k3.metric("Diana's Budget", f"${bankroll:.2f}"); k4.metric("Pending Picks", open_cnt)
st.divider()
if chk_sp:
  with st.expander(f"🏀 Sports ({len(sp_r)})", expanded=True): render_deals_tab(sp_r, "Time (EST)", "Pick", "Sports", "sp")
if chk_wx:
  with st.expander(f"☀️ Weather ({len(wx_r)})", expanded=True): render_deals_tab(wx_r, "NWS High", "Contract", "Weather", "wx")
if chk_po:
  with st.expander(f"🏛️ Politics ({len(po_r)})", expanded=True): render_deals_tab(po_r, "Poly Odds", "Event", "Politics", "po")
if chk_lg:
  with st.expander(f"📒 Diana's Trade Log ({len(t_rows)})", expanded=True):
    if t_rows:
      ed = st.data_editor(t_rows, column_config={"Result": st.column_config.SelectboxColumn(options=["Pending", "Won", "Lost"])}, width="stretch", hide_index=True)
      if st.button("Update Results"):
        with open("my_trades.csv", "w", newline="") as f:
          w = csv.DictWriter(f, fieldnames=ed[0].keys()); w.writeheader(); w.writerows(ed)
        st.success("Results updated.")
      won = [r for r in ed if r.get("Result") == "Won"]
      lost = [r for r in ed if r.get("Result") == "Lost"]
      net_pl = round(sum(float(r["Shares"]) * (1.0 - float(r["Paid ¢"]) / 100.0) for r in won) - sum(float(r["Cost ($)"]) for r in lost), 2)
      m1, m2, m3 = st.columns(3)
      m1.metric("Saved Picks", len(ed)); m2.metric("Record", f"{len(won)}W - {len(lost)}L"); m3.metric("Net Profit / Loss", f"${net_pl:+.2f}")
    else: st.info("No picks saved yet. Click 💾 next to any row to log one.")
