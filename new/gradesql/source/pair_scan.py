"""Check all cross-text positive result pairs together under each SQLite scan direction."""
import json
from pathlib import Path
import sqlite3


def main():
    ledger=json.loads(Path('ledger.json').read_bytes());pools=json.loads(Path('private-pools.json').read_bytes());pairs=[]
    for q in ledger:
        exe=q['executions'];texts=list(dict.fromkeys(pools[q['q']]))
        for i,left in enumerate(exe):
            for j in range(i):
                right=exe[j]
                if not(left['tier']>0 and left['result']==right['result']):continue
                db=sqlite3.connect(Path('data',str(q['family'])+'.db').resolve().as_uri()+'?mode=ro',uri=True);db.execute('PRAGMA query_only=ON')
                def rows(text):
                    c=db.execute(text);return len(c.description),tuple(tuple((type(v).__name__,v) for v in row) for row in c)
                flags=[]
                for reverse in (0,1):
                    db.execute('PRAGMA reverse_unordered_selects='+str(reverse));flags.append(rows(texts[i])==rows(texts[j]))
                db.close();pairs.append(dict(q=q['q'],texts=[j,i],ordinary=flags[0],reverse=flags[1]))
    Path('pair-scan.json').write_text(json.dumps(pairs)+'\n',encoding='utf8')
    print('checked positive text pairs',len(pairs))


if __name__=='__main__':main()
