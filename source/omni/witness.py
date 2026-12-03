from collections import Counter
import sqlite3,json
from observe import DATA,fmt
def physical():
    qid=1607
    row=json.loads((DATA/"omni7.jsonl").read_text().splitlines()[qid])
    s=list(dict.fromkeys(row["samples"]))
    assert row["db"]=="car_racing" and len(s)==2 and [row["samples"].count(x) for x in s]==[2,6]
    d=sqlite3.connect(":memory:")
    source=sqlite3.connect(f"file:{DATA}/db/car_racing.sqlite?mode=ro&immutable=1",uri=True)
    source.backup(d);source.close()
    d.execute("PRAGMA foreign_keys=ON")
    def world():
        assert d.execute("pragma integrity_check").fetchall()==[("ok",)]
        assert not d.execute("pragma foreign_key_check").fetchall()
        vals=[d.execute(fmt(text)).fetchall() for text in s]
        counts=Counter(frozenset(d.execute(t).fetchall()) for t in row["samples"])
        win=max(counts,key=counts.get)
        return {"raw_scalar_values":[v[0][0] for v in vals],"native_winner":next(i for i,v in enumerate(vals) if frozenset(v)==win)}
    a=world()
    cur=d.execute("update driver set Points='99' where Driver_ID=(select min(Driver_ID) from driver where Points='146')")
    assert cur.rowcount==1
    b=world()
    assert a=={"raw_scalar_values":[4,4],"native_winner":0}
    assert b=={"raw_scalar_values":[3,4],"native_winner":1}
    d.close()
    return {"id":qid,"db":"car_racing","weights":[2,6],"original":a,"memory_copy":b,"prefix_sql":1,
            "foreign_key_violations":[0,0],"integrity":["ok","ok"]}


if __name__=="__main__":
    print(json.dumps(physical(),indent=2))
