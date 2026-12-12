"""Exercise the comment counterexample through the SQLite collector and both vote schedules."""
import argparse
from contextlib import nullcontext
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

import observe

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "schedules"))
sys.path.insert(0, str(ROOT / "policies"))
import vote_replay
import voting


def check(parse_shapes=False):
    a = "SELECT DISTINCT column1 FROM (VALUES (1),(2))"
    b = a + " ORDER /*c*/ BY column1 DESC"
    for separator in (" ", "/**/", " -- text\n", "/*a*/\t/*b*/"):
        assert observe.order_sensitive(a + " oRdEr" + separator + "bY column1")
    assert observe.order_sensitive("SELECT * FROM (" + b + ")")
    assert not observe.order_sensitive("""SELECT 'ORDER BY', "ORDER BY", `ORDER BY`, [ORDER BY] /* ORDER BY */""")
    assert not observe.order_sensitive(a + " -- ORDER BY column1")
    assert observe.requires_order([a + " ORD/**/ER BY column1"])  # renderer joins tokens
    assert observe.lex("SELECT ? ORDER /*c*/ BY 1") is None
    assert observe.order_sensitive("SELECT ? ORDER /*c*/ BY 1")  # unsupported input
    assert observe.order_sensitive("SELECT ? ORDER /*")          # uncertain comment

    # The offline fixture supplies the two recorded static hints. --parse-shapes
    # recomputes them with the acquisition dependency. Both paths execute the SQL.
    hints = {a: (1, False, True), b: (0, False, False)}
    static = nullcontext() if parse_shapes else patch.object(observe, "static", side_effect=hints.__getitem__)
    connect = sqlite3.connect
    row = dict(samples=[a] + [b] * 7, id=0, db="synthetic")
    with static, patch.object(sqlite3, "connect", lambda *args, **kwargs: connect(":memory:")):
        q = observe.observe(7, row, a)
    assert q["ordered"] and q["author_match"] and q["native_rep"] == 0
    assert not q["clock"] and not q["unordered_limit"]
    u, v = q["u"]
    assert u["safe"] and v["safe"] and u["shape"][2]
    assert u["native"] == v["native"] >= 0 and u["bag"] == v["bag"] >= 0
    assert u["seq"] != v["seq"] and u["full"] != v["full"]

    def replay(ordered):
        observations = [dict(o, ordered=ordered, full=o["full"] if ordered else o["bag"]) for o in q["u"]]
        pool = ("synthetic", 0, 0, voting.certificates, q["slots"], observations, False)
        return vote_replay.replay(pool, None)

    # Negative control: the original bag flag certified reversed rows after B alone.
    old = replay(False)[0]
    assert (old["G"], old["G_pick"], old["exhaustive_slot"]) == (1, 1, 0)
    for result in replay(q["ordered"]):
        assert result["G"] == result["R"] == 2
        assert result["G_pick"] == result["R_pick"] == result["exhaustive_slot"] == 0
    print("Verified comment-separated ORDER BY on SQLite and both voting schedules.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parse-shapes", action="store_true", help="use acquisition SQLGlot instead of fixture hints")
    check(parser.parse_args().parse_shapes)
