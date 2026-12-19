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
st.markdown("<div class='key-bar'><b>Welcome, Diana.</b> &nbsp;|&nbsp; <b>Color Key:</b> <span class='pill-buy'>Buy Now</span> Instant fill at asking price &nbsp; <span class='pill-lim'>Limit</span> Zero-fee bid 1¢ above best offer &nbsp; <span class='pill-wat'>Watch</span> Below discount target</div>", unsafe_allow_html=True)
with st.sidebar:
  st.header("Diana's Settings")
  api_key = st.text_input("Odds API Key", value=os.getenv("ODDS_API_KEY", ""), type="password")
  bankroll = st.number_input("Diana's Budget ($)", min_value=5.0, value=35.0, step=5.0)
  min_edge = st.slider("Min Discount / Edge (%)", 0.5, 5.0, 1.0, 0.25)
  st.divider()
  st.caption(f"Local Time: {datetime.now(EST).strftime('%I:%M %p EST')}")

def save_trade(cat, pick, fair_c, order_c, edge, qty, risk):
  fname = "my_trades.csv"
  exists = os.path.isfile(fname)
  with open(fname, "a", newline="") as f:
    w = csv.writer(f)
    if not exists:
      w.writerow(["Date", "Category", "Pick", "Fair ¢", "Paid ¢", "Edge %", "Shares", "Cost ($)", "Result"])
    w.writerow([datetime.now(EST).strftime("%b %d %I:%M %p"), cat, pick, fair_c, order_c, edge, qty, risk, "Pending"])
def apply_filters(df, q, act_f, sort_by):
  if df.empty: return df
  out = df.copy()
  if act_f == "Actionable Only": out = out[out["Action"].isin(["Buy Now", "Limit Order"]) & (out["_qty"] > 0)]
  elif act_f != "All (incl. Watch)": out = out[out["Action"] == act_f]
  if q.strip(): out = out[out.apply(lambda r: q.lower() in str(r.to_dict()).lower(), axis=1)]
  col = {"Highest Edge": "_edge", "Lowest Price": "_order_c", "Largest Bet": "_risk"}[sort_by]
  return out.sort_values(col, ascending=(sort_by == "Lowest Price")).reset_index(drop=True)

def render_deals_tab(df, sub_col, label_col, category_name, key_prefix):
  if df.empty:
    st.info(f"No matching {category_name} deals right now.")
    return
  h1, h2, h3, h4 = st.columns([0.9, 4.3, 1.25, 0.65])
  h1.caption("**Order**"); h2.caption("**Deal Summary (Click 💡 for explanation & steps)**"); h3.caption("**Suggested**"); h4.caption("**Save**")
  for idx, r in df.head(25).iterrows():
    is_buy, is_lim = "Buy" in r["Action"], "Limit" in r["Action"]
    pill = f"<span class='{'pill-buy' if is_buy else ('pill-lim' if is_lim else 'pill-wat')}'>{'Buy Now' if is_buy else ('Limit' if is_lim else 'Watch')}</span>"
    short_pick = r[label_col].replace("Will the maximum temperature be ", "").replace(" on ", " | ").replace("?", "")
    prefix = f"{r['City']}: " if "City" in r and r["City"] not in short_pick else ""
    c1, c2, c3, c4 = st.columns([0.9, 4.3, 1.25, 0.65])
    c1.markdown(pill, unsafe_allow_html=True)
    s_txt, s_pop = c2.columns([6.5, 0.8])
    s_txt.markdown(f"**{prefix}{short_pick}** — {r[sub_col]} | Fair **{r['_fair_c']}¢** vs Kalshi **{r['_order_c']}¢** (**+{r['_edge']:.1f}%**)")
    with s_pop.popover("💡"):
      st.markdown(f"**Why Diana has an edge:** Benchmark odds price this at **{r['_fair_c']}¢**, while Kalshi is at **{r['_order_c']}¢** (**+{r['_edge']:.1f}%** net discount after fees).\n\n**1. Search Kalshi:** `{r.get('_stkr', r.get('_matchup', ''))}`\n\n**2. Order:** {r['Action']} — **{r.get('_side', 'Yes')}** at **{r['_order_c']}¢**\n\n**3. Position:** **{r['_qty']} shares** (${r['_risk']:.2f} cost -> ${r['_qty']:.2f} payout)")
      sim_q = st.slider("Simulate Shares", 1, max(20, int(bankroll // max(r["_eff"], 0.05))), max(1, int(r["_qty"])), key=f"sim_{key_prefix}_{idx}")
      sim_cost = round(sim_q * r["_eff"], 2)
      st.caption(f"Cost: **${sim_cost:.2f}** | Win Payout: **${sim_q:.2f}** | Net Profit: **+${sim_q - sim_cost:.2f}**")
    c3.write(f"{r['_qty']} sh (${r['_risk']:.2f})")
    if c4.button("Save", key=f"sv_{key_prefix}_{idx}"):
      save_trade(category_name, short_pick, r["_fair_c"], r["_order_c"], r["_edge"], r["_qty"], r["_risk"])
      st.toast(f"Saved for Diana: {short_pick}")
c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1.1, 1.3])
chk_sp = c1.checkbox("Sports", value=True, key="k_sp")
chk_wx = c2.checkbox("Weather", value=True, key="k_wx")
chk_po = c3.checkbox("Politics", value=True, key="k_po")
chk_lg = c4.checkbox("Trade Log", value=False, key="k_lg")
if c5.button("Scan Checked", type="primary", width="stretch", key="k_run"):
  picked = [lbl for on, lbl in ((chk_sp, "Sports"), (chk_wx, "Weather"), (chk_po, "Politics")) if on]
  if not picked: st.warning("Select Sports, Weather, or Politics above.")
  else:
    with st.spinner(f"Scanning {', '.join(picked)} for Diana..."):
      if chk_wx: st.session_state["wx_df"] = scan_weather(bankroll, min_edge)
      if chk_po: st.session_state["pol_df"] = scan_politics(bankroll, min_edge)
      if chk_sp:
        if api_key: st.session_state["sp_df"] = scan_sports(api_key, bankroll, min_edge)
        else: st.warning("Add your Odds API Key in the sidebar to scan Sports.")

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
  else: st.info("No picks saved yet. Click Save next to any row to log one.")
