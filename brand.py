import streamlit as st

def apply_brand():
  st.markdown("""<style>
html, body, [class*="css"] { font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important; color: #1c2d3d; }
h1 { color: #1c2d3d !important; border-bottom: 3px solid #dc763a; padding-bottom: 8px; font-weight: 700 !important; }
h2, h3 { color: #446386 !important; font-weight: 600 !important; }
[data-testid="stSidebar"] { background-color: #1c2d3d !important; border-right: 3px solid #dc763a; }
[data-testid="stSidebar"] * { color: #f6efd9 !important; }
[data-testid="stSidebar"] input { background-color: #f6efd9 !important; color: #1c2d3d !important; border: 1px solid #446386 !important; }
.stButton > button { background-color: #446386 !important; color: #f6efd9 !important; border: 1px solid #1c2d3d !important; border-radius: 5px; font-weight: 600; }
.stButton > button:hover { background-color: #dc763a !important; color: #f6efd9 !important; border-color: #1c2d3d !important; }
[data-testid="stMetric"] { background-color: #ece2c6; border: 1px solid #446386; border-left: 4px solid #dc763a; padding: 10px 14px; border-radius: 6px; }
.pill-buy { background:#1c2d3d; color:#f6efd9; padding:3px 9px; border-radius:4px; font-size:0.8rem; font-weight:600; }
.pill-lim { background:#446386; color:#f6efd9; padding:3px 9px; border-radius:4px; font-size:0.8rem; font-weight:600; }
.pill-wat { background:#ece2c6; color:#1c2d3d; border:1px solid #1c2d3d; padding:3px 9px; border-radius:4px; font-size:0.8rem; font-weight:600; }
.key-bar { background:#ece2c6; border:1px solid #446386; border-left:4px solid #dc763a; padding:8px 12px; border-radius:6px; margin-bottom:12px; font-size:0.88rem; }
</style>""", unsafe_allow_html=True)
