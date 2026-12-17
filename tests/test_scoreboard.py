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
