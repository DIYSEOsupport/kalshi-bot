#!/usr/bin/env python3
"""Practice scoreboard for the safe compounder. Never places orders.

  scoreboard.py check   scan once, record new pretend buys, settle finished ones
  scoreboard.py         print the score
"""
import asyncio
import math
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "scoreboard.db"


def fee_cents(price):
    # shortcut: taker rate on every trade, rounded up (maker fees are lower); refine before real money
    p = price / 100
    return math.ceil(round(7 * p * (1 - p), 9))


def connect(path=DB):
    db = sqlite3.connect(path, timeout=30)
    db.execute("""CREATE TABLE IF NOT EXISTS trades (ticker TEXT PRIMARY KEY, title TEXT,
                  price REAL, found REAL, result TEXT, net REAL)""")
    db.execute("CREATE TABLE IF NOT EXISTS last_ok (id INTEGER PRIMARY KEY CHECK (id = 1), at REAL)")
    return db


def record(db, opp):
    with db:
        db.execute("INSERT OR IGNORE INTO trades (ticker, title, price, found) VALUES (?,?,?,?)",
                   (opp["ticker"], opp["title"], round(opp["our_price"] * 100, 2), time.time()))


def settle(db, ticker, market):
    result = market.get("result")
    if result not in ("yes", "no"):
        if market.get("status") not in ("finalized", "settled"):
            return
        result = "void"
    (price,) = db.execute("SELECT price FROM trades WHERE ticker = ?", (ticker,)).fetchone()
    net = {"no": 100 - price - fee_cents(price), "yes": -price - fee_cents(price), "void": 0}[result]
    with db:
        db.execute("UPDATE trades SET result = ?, net = ? WHERE ticker = ?", (result, net, ticker))


def save_for_widget(db, path=Path("/mnt/shared/GoogleDrive/MyDrive/kalshi-scoreboard.txt")):
    n = dict(db.execute("SELECT COALESCE(result, 'open'), COUNT(*) FROM trades GROUP BY 1"))
    (net,) = db.execute("SELECT COALESCE(SUM(net), 0) FROM trades").fetchone()
    path.write_text(f"trades: {sum(n.values())}\nwon: {n.get('no', 0)}\nlost: {n.get('yes', 0)}\n"
                    f"waiting: {n.get('open', 0)}\ncents: {round(net)}\nchecked: {int(time.time())}\n"
                    + "".join(f"trade: {t} ~ {p:g} ~ {r} ~ {' '.join((title or t).split())}\n" for t, p, r, title in
                              db.execute("SELECT ticker, price, COALESCE(result, 'open'), title FROM trades"
                                         " ORDER BY found DESC LIMIT 5")))


def summary(db, now):
    n = dict(db.execute("SELECT COALESCE(result, 'open'), COUNT(*) FROM trades GROUP BY 1"))
    (net,) = db.execute("SELECT COALESCE(SUM(net), 0) FROM trades").fetchone()
    won, lost = n.get("no", 0), n.get("yes", 0)
    money = "even" if round(net) == 0 else f"{'up' if net > 0 else 'down'} {abs(net):.0f}¢"
    line = f"{sum(n.values())} trades, {won} won, {lost} lost, {money}."
    if n.get("open"):
        line += f" {n['open']} still waiting for an answer."
    if n.get("void"):
        line += f" {n['void']} cancelled."
    row = db.execute("SELECT at FROM last_ok").fetchone()
    if not row:
        line += " No check has finished yet."
    else:
        hours = (now - row[0]) / 3600
        line += f" Last good check: {round(hours * 60)} min ago." if hours < 2 else \
                f" WARNING: no good check for {hours:.0f} hours."
    return line


async def check(db):
    os.chdir(ROOT)  # the bot reads .env from the working folder
    sys.path.insert(0, str(ROOT))
    from kalshi_toolbox.clients.kalshi_client import KalshiClient
    from kalshi_toolbox.strategies.safe_compounder import SafeCompounder

    client = KalshiClient()
    try:
        await client.get_balance()  # fails loudly on a bad key or no internet
        bot = SafeCompounder(client, dry_run=True)
        # only the read steps; run() and the order-placing step are never called
        markets = await bot._fetch_all_markets()
        if not markets:
            raise RuntimeError("Kalshi returned no markets")
        opps = await bot._check_orderbook_and_price(bot._find_no_candidates(markets))
        for opp in opps:
            record(db, opp)
        failed = 0
        for (ticker,) in db.execute("SELECT ticker FROM trades WHERE result IS NULL").fetchall():
            try:
                settle(db, ticker, (await client.get_market(ticker))["market"])
            except Exception as e:
                failed += 1
                print(f"could not check {ticker}: {e}")
        if failed:
            raise RuntimeError(f"{failed} open trades could not be checked")
        with db:
            db.execute("INSERT OR REPLACE INTO last_ok VALUES (1, ?)", (time.time(),))
        print(f"{len(markets)} markets, {len(opps)} bargains")
    finally:
        await client.close()


if __name__ == "__main__":
    db = connect()
    if sys.argv[1:] == ["check"]:
        asyncio.run(check(db))  # raises on failure, so the Drive copy keeps its old time
        save_for_widget(db)
    print(summary(db, time.time()))
