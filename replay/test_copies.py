"""Check the five families on a small database with the paper's opening example."""

import shutil
import sqlite3 as sq
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from copies import FAMILIES, INSERTS, PARTS, audit, describe, make_copy, perturb

LISTED = "SELECT charge_type, amount FROM charges"
SUMMED = "SELECT charge_type, SUM(amount) FROM charges GROUP BY charge_type"
OLDEST = "SELECT name FROM dogs ORDER BY age DESC LIMIT 1"
ALL_OLDEST = "SELECT name FROM dogs WHERE age = (SELECT MAX(age) FROM dogs)"


def build(path):
    with closing(sq.connect(path)) as db:
        db.executescript("""
            create table charges(id integer primary key, charge_type text, amount real, day text);
            create table dogs(id integer primary key, name text not null, age integer, tag text unique);
            create table visits(dog integer, visit integer, cost real, primary key(dog, visit), foreign key(dog) references dogs(id));
            create table links(dog integer, charge integer, primary key(dog, charge),
                               foreign key(dog) references dogs(id), foreign key(charge) references charges(id));
            """)
        db.executemany(
            "insert into charges values (?,?,?,?)",
            [(i, f"type {i}", 10.0 * i, f"2020-01-{i:02d}") for i in range(1, 21)],
        )
        db.executemany(
            "insert into dogs values (?,?,?,?)", [(i, f"dog {i}", i, f"t{i}") for i in range(1, 31)]
        )
        db.executemany(
            "insert into visits values (?,?,?)", [(i % 30 + 1, i, i / 2) for i in range(60)]
        )
        db.executemany("insert into links values (?,?)", [(i, i) for i in range(1, 21)])
        db.commit()


def rows(db, sql):
    return sorted(db.execute(sql).fetchall(), key=repr)


with TemporaryDirectory() as folder:
    source = Path(folder) / "toy.sqlite"
    build(source)
    for family in ("deletion", *FAMILIES):
        make_copy(source, Path(folder) / f"cli-{family}.sqlite", family, 0)
    info = describe(source)
    t = info["tables"]
    assert t["links"]["fresh"] is None and t["visits"]["fresh"] == {"visit": ("integer", 60)}
    assert t["dogs"]["fresh"] == {"id": ("integer", 30), "tag": ("text", 0)}
    assert t["dogs"]["nullable"] == ["age"] and t["dogs"]["cells"] == ["name", "age"]
    assert t["charges"]["names"] == ["charge_type"] and t["charges"]["measures"] == [
        "amount",
        "day",
    ]
    with closing(sq.connect(source)) as db:
        assert rows(db, LISTED) == rows(db, SUMMED)
        assert rows(db, OLDEST) == rows(db, ALL_OLDEST)
    split, oldest, total = {}, {}, {}
    for family in FAMILIES:
        split[family], oldest[family], total[family] = 0, 0, 0
        for b in range(PARTS):
            image = Path(folder) / f"{family}{b}.sqlite"
            shutil.copyfile(source, image)
            with closing(sq.connect(image, isolation_level=None)) as db:
                db.execute("attach ? as src", (str(source),))
                counts = audit(db, family, info, perturb(db, "toy", family, b, info))
                total[family] += counts["charges"]
                split[family] += rows(db, LISTED) != rows(db, SUMMED)
                oldest[family] += rows(db, OLDEST) != rows(db, ALL_OLDEST)
                assert db.execute("pragma main.foreign_key_check").fetchall() == []
                if family == "record" and counts["charges"]:
                    # An existing type gains a charge with another amount or day.
                    assert (
                        db.execute(
                            "select max(n) from (select count(*) n from main.charges group by charge_type)"
                        ).fetchone()[0]
                        == 2
                    )
                if family == "missing":
                    assert not db.execute(
                        "select count(*) from main.dogs where name is null"
                    ).fetchone()[0]
    assert all(total[f] == 20 for f in INSERTS) and total["missing"] == 60
    # New rows of an existing type separate the pair. Renamed or merely missing values need not.
    assert split["repeat"] and split["record"]
    # The oldest dog gains a partner of the same age in the one copy that holds its part.
    assert oldest["repeat"] == oldest["tie"] == 1 and oldest["missing"] == 0
    # Withholding rows leaves one charge per type, so the pair agrees on every such copy.
    with closing(sq.connect(source)) as db:
        for i in range(1, 21):
            db.execute("delete from charges where id=?", (i,))
            assert rows(db, LISTED) == rows(db, SUMMED)
    print("Copies, of", PARTS, "on which listing and summing differ", split)
    print("Copies on which LIMIT 1 hides a tie", oldest)


def check_mismatch():
    """Cover a non-unique parent key, a separate orphan and a composite link."""
    from copies import violations

    with TemporaryDirectory() as root:
        src = Path(root) / "original.sqlite"
        with closing(sq.connect(src, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.executescript("""
                create table parent(id integer primary key, a text collate nocase, b integer);
                create table malformed(id integer primary key, x text, y text,
                    foreign key(x, y) references parent(a, b), foreign key(y) references parent(id));
                create table child(id integer primary key, p integer references parent(id));
                insert into parent values(1,'A',1),(2,'a',1);
                insert into malformed values(1,'a','01'),(2,null,'1'),(3,'b','1'),(4,null,'99');
                insert into child values(1,1),(2,99),(3,null);
            """)
            try:
                db.execute("PRAGMA foreign_key_check").fetchall()
            except sq.Error as exc:
                assert "foreign key mismatch" in str(exc).lower()
            else:
                raise AssertionError("The fixture must trigger SQLite's schema mismatch")
            expected = {("malformed", 3), ("malformed", 4), ("child", 2)}
            assert {(r[0], r[1]) for r in violations(db)} == expected
        d = describe(src)
        assert len(d["bad"]) == 3
        for fam in INSERTS:
            inserted = 0
            for i in range(PARTS):
                img = Path(root) / "test.sqlite"
                shutil.copyfile(src, img)
                with closing(sq.connect(img, isolation_level=None)) as db:
                    db.execute("PRAGMA foreign_keys=OFF")
                    db.execute("ATTACH ? AS src", (str(src),))
                    changed = perturb(db, "fixture", fam, i, d)
                    inserted += changed["child"]
                    assert not violations(db) - set(map(tuple, d["bad"]))
                    db.execute("INSERT INTO child VALUES(1000, 123456)")
                    assert ("child", 1000, "parent", 0) in violations(db)
            assert inserted == 2
    print("Mismatched declarations, NULLs, composite links and orphans passed.")


check_mismatch()
