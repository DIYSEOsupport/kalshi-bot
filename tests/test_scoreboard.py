import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "scoreboard", Path(__file__).resolve().parents[1] / "scripts" / "scoreboard.py")
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)


def test_scoreboard():
    db = sb.connect(":memory:")
    for t in ("WIN", "LOSE", "VOID", "OPEN"):
        sb.record(db, {"ticker": t, "title": t, "our_price": 0.90})
    sb.record(db, {"ticker": "WIN", "title": "again", "our_price": 0.50})  # counted once
    sb.settle(db, "WIN", {"result": "no"})
    sb.settle(db, "LOSE", {"result": "yes"})
    sb.settle(db, "VOID", {"result": "", "status": "finalized"})
    sb.settle(db, "OPEN", {"result": "", "status": "active"})
    assert sb.fee_cents(90) == 1
    assert sb.summary(db, 0) == ("4 trades, 1 won, 1 lost, down 82¢. 1 still waiting for an answer."
                                 " 1 cancelled. No check has finished yet.")


def test_widget_file_and_check_clock(tmp_path):
    db = sb.connect(":memory:")
    sb.record(db, {"ticker": "WIN", "title": "Will  it\nrain?", "our_price": 0.95})
    sb.settle(db, "WIN", {"result": "no"})
    out = tmp_path / "widget.txt"
    sb.save_for_widget(db, out)
    text = out.read_text()
    assert "trades: 1\nwon: 1\nlost: 0\nwaiting: 0\ncents: 4\n" in text  # 100 - 95 - 1¢ fee
    assert "trade: WIN ~ 95 ~ no ~ Will it rain?\n" in text  # title squeezed to one line
    with db:
        db.execute("INSERT INTO last_ok VALUES (1, 1000)")
    assert sb.summary(db, 1000 + 600).endswith("Last good check: 10 min ago.")
    assert sb.summary(db, 1000 + 5 * 3600).endswith("WARNING: no good check for 5 hours.")


def test_check_failure_keeps_old_time(monkeypatch, tmp_path):
    import asyncio
    import pytest
    from kalshi_toolbox.clients import kalshi_client
    from kalshi_toolbox.strategies import safe_compounder

    markets = {"OLD": {"result": "no"}}

    class Client:
        async def get_balance(self): return {}
        async def get_market(self, t): return {"market": markets[t]}  # KeyError for unknown
        async def close(self): pass

    class Bot:
        def __init__(self, client, dry_run): assert dry_run  # never a live bot
        async def _fetch_all_markets(self): return ["m"]
        def _find_no_candidates(self, m): return m
        async def _check_orderbook_and_price(self, c):
            return [{"ticker": "NEW", "title": "new", "our_price": 0.9}]

    monkeypatch.setattr(kalshi_client, "KalshiClient", Client)
    monkeypatch.setattr(safe_compounder, "SafeCompounder", Bot)
    monkeypatch.chdir(tmp_path)  # check() changes folder; put it back afterwards
    db = sb.connect(":memory:")
    sb.record(db, {"ticker": "OLD", "title": "old", "our_price": 0.9})

    with pytest.raises(RuntimeError, match="1 open trades"):  # NEW can't be looked up
        asyncio.run(sb.check(db))
    assert db.execute("SELECT at FROM last_ok").fetchone() is None
    assert db.execute("SELECT result FROM trades WHERE ticker = 'OLD'").fetchone() == ("no",)

    markets["NEW"] = {"result": "", "status": "active"}
    asyncio.run(sb.check(db))
    assert db.execute("SELECT at FROM last_ok").fetchone() is not None
