import csv
from datetime import datetime
import os
from zoneinfo import ZoneInfo
import pandas as pd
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
def save_trade(cat, pick, fair_c, order_c, edge, qty, risk):
  fname, exists = "my_trades.csv", os.path.isfile("my_trades.csv")
  with open(fname, "a", newline="") as f:
    w = csv.writer(f)
    if not exists:
      w.writerow(["Date", "Category", "Pick", "Fair ¢", "Paid ¢", "Edge %", "Shares", "Cost ($)", "Result"])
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
def apply_filters(df, q, act_f, sort_by):
  if df.empty: return df
  out = df.copy()
  if act_f == "Actionable Only": out = out[out["Action"].isin(["Buy Now", "Limit Order"]) & (out["_qty"] > 0)]
  elif act_f != "All (incl. Watch)": out = out[out["Action"] == act_f]
  if q.strip(): out = out[out.apply(lambda r: q.lower() in str(r.to_dict()).lower(), axis=1)]
  col = {"Highest Edge": "_edge", "Lowest Price": "_order_c", "Largest Bet": "_risk"}[sort_by]
  return out.sort_values(col, ascending=(sort_by == "Lowest Price")).reset_index(drop=True)

def render_deals_tab(df, sub_col, label_col, category_name, key_prefix):
  if df.empty: st.info(f"No matching {category_name} deals right now."); return
  h1, h2, h3, h4, h5 = st.columns([0.85, 3.8, 0.55, 1.25, 0.45])
  h1.caption("**Type**"); h2.caption("**Deal Summary**"); h3.caption("**Calc**"); h4.caption("**Bet**"); h5.caption("**Save**")
  for idx, r in df.head(25).iterrows():
    badge = "🟢 Buy" if "Buy" in r["Action"] else ("🟡 Limit" if "Limit" in r["Action"] else "⚪ Watch")
    short_pick = r[label_col].replace("Will the maximum temperature be ", "").replace(" on ", " | ").replace("?", "")
    pick_lbl = f"{r['City']}: {short_pick}" if "City" in r and r["City"] not in short_pick else short_pick
    qty, risk = int(r["_qty"]), float(r["_risk"])
    c1, c2, c3, c4, c5 = st.columns([0.85, 3.8, 0.55, 1.25, 0.45])
    c1.markdown(f"**{badge}**")
    c2.markdown(f"**{pick_lbl}** ({r[sub_col]} | Worth {r['_fair_c']}¢ vs {r['_order_c']}¢)")
    if c3.button("💡", key=f"pop_{key_prefix}_{idx}"):
      show_deal_popup({"pick": pick_lbl, "fair_c": r["_fair_c"], "order_c": r["_order_c"], "edge": r["_edge"], "qty": qty, "eff": r["_eff"], "matchup": r.get("_stkr") or r.get("_matchup") or pick_lbl, "side": r.get("_side") or "Yes", "act": "**Buy Now** at" if "Buy" in r["Action"] else "set a **Limit Order** at"}, bankroll)
    c4.write(f"Buy {qty} (${risk:.2f})")
    if c5.button("💾", key=f"sv_{key_prefix}_{idx}"):
      save_trade(category_name, short_pick, r["_fair_c"], r["_order_c"], r["_edge"], qty, risk); st.toast("Saved!")
c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1.1, 1.3])
chk_sp, chk_wx, chk_po, chk_lg = c1.checkbox("Sports", True), c2.checkbox("Weather", True), c3.checkbox("Politics", True), c4.checkbox("Trade Log", False)
if c5.button("Scan Checked", type="primary", width="stretch"):
  picked = [l for on, l in ((chk_sp, "Sports"), (chk_wx, "Weather"), (chk_po, "Politics")) if on]
  if not picked: st.warning("Select Sports, Weather, or Politics above.")
  else:
    with st.spinner(f"Scanning {', '.join(picked)} for Diana..."):
      if chk_wx: st.session_state["wx_df"] = scan_weather(bankroll, min_edge)
      if chk_po: st.session_state["pol_df"] = scan_politics(bankroll, min_edge)
      if chk_sp:
        if api_key: st.session_state["sp_df"] = scan_sports(api_key, bankroll, min_edge)
        else: st.warning("Add Odds API Key in sidebar to scan Sports.")
f1, f2, f3 = st.columns([2.2, 1.3, 1.2])
q_txt = f1.text_input("Filter Deals", placeholder="Search team, city, candidate, or ticker...")
act_f = f2.selectbox("Show Orders", ["Actionable Only", "Buy Now", "Limit Order", "All (incl. Watch)"])
sort_by = f3.selectbox("Sort By", ["Highest Edge", "Lowest Price", "Largest Bet"])
sp_df = apply_filters(st.session_state.get("sp_df", pd.DataFrame()), q_txt, act_f, sort_by)
wx_df = apply_filters(st.session_state.get("wx_df", pd.DataFrame()), q_txt, act_f, sort_by)
po_df = apply_filters(st.session_state.get("pol_df", pd.DataFrame()), q_txt, act_f, sort_by)
all_dfs = [d for d in (sp_df, wx_df, po_df) if not d.empty]
comb = pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()
act_cnt = len(comb[comb["Action"].isin(["Buy Now", "Limit Order"])]) if not comb.empty else 0
top_e = f"+{comb['_edge'].max():.1f}%" if not comb.empty else "—"
open_cnt = len(pd.read_csv("my_trades.csv").query("Result == 'Pending'")) if os.path.isfile("my_trades.csv") else 0
k1, k2, k3, k4 = st.columns(4)
k1.metric("Actionable Deals", act_cnt); k2.metric("Best Discount", top_e); k3.metric("Diana's Budget", f"${bankroll:.2f}"); k4.metric("Pending Picks", open_cnt)
st.divider()
if chk_sp: st.subheader("Sports"); render_deals_tab(sp_df, "Time (EST)", "Pick", "Sports", "sp")
if chk_wx: st.subheader("Weather"); render_deals_tab(wx_df, "NWS High", "Contract", "Weather", "wx")
if chk_po: st.subheader("Politics"); render_deals_tab(po_df, "Poly Odds", "Event", "Politics", "po")
if chk_lg:
  st.subheader("Diana's Trade Log")
  if os.path.isfile("my_trades.csv"):
    tdf = pd.read_csv("my_trades.csv")
    ed = st.data_editor(tdf, column_config={"Result": st.column_config.SelectboxColumn(options=["Pending", "Won", "Lost"])}, width="stretch", hide_index=True)
    if st.button("Update Results"): ed.to_csv("my_trades.csv", index=False); st.success("Results updated.")
    won, lost = ed[ed["Result"] == "Won"], ed[ed["Result"] == "Lost"]
    net_pl = round((won["Shares"] * (1.0 - won["Paid ¢"] / 100.0)).sum() - lost["Cost ($)"].sum(), 2)
    m1, m2, m3 = st.columns(3)
    m1.metric("Saved Picks", len(ed)); m2.metric("Record", f"{len(won)}W - {len(lost)}L"); m3.metric("Net Profit / Loss", f"${net_pl:+.2f}")
  else: st.info("No picks saved yet. Click 💾 next to any row to log one.")
