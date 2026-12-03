"""SSH worker only. Audit static hazards and complete two-direction SQLite replay on the same images."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re
import sqlite3
from acquire import write
from verify_worker import execute


def main():
    rows=json.loads(Path('ledger.json').read_bytes()); pools=json.loads(Path('private-pools.json').read_bytes());out=[]
    for row,slots in zip(rows,pools,strict=True):
        logs=[]
        if slots:
            conn=sqlite3.connect(Path('data',f"{row['family']}.db").resolve().as_uri()+'?mode=ro',uri=True);conn.execute('PRAGMA query_only=ON')
            texts=list(dict.fromkeys(slots));assert len(texts)==len(row['executions'])
            with TemporaryDirectory() as tmp:
                for rec,txt in zip(row['executions'],texts,strict=True):
                    tid=rec['text'];risk=dict(limit=bool(re.search(r'\blimit\b',txt,re.I)),ordered=bool(re.search(r'\border\s+by\b',txt,re.I)),date=bool(re.search(r'\b(?:current_date|current_time|current_timestamp|(?:date|time|datetime|julianday|strftime|unixepoch|timediff)\s*\()',txt,re.I)),volatile=bool(re.search(r'\b(?:random|randomblob|last_insert_rowid|changes|total_changes|sqlite_version|sqlite_source_id)\s*\(',txt,re.I)))
                    stable=False;num=0;elapsed=0.
                    if rec['issued']:
                        observations=[]
                        for d in (0,1):
                            conn.execute('PRAGMA reverse_unordered_selects='+str(d));(tier,digest,n),seconds=execute(conn,txt,Path(tmp)/str(d));observations.append((tier,digest,n));elapsed+=seconds;num+=1
                        stable=observations[0]==observations[1] and observations[0][0]==rec['tier'] and observations[0][2]==rec['rows'] and observations[0][1]==rec['result_hash'] and observations[0][0]>0
                        if stable:
                            import filecmp
                            stable=filecmp.cmp(Path(tmp)/'0',Path(tmp)/'1',shallow=False)
                    allow=stable and rec['rows']<=1 and not (risk['limit'] or risk['date'] or risk['volatile'])
                    logs.append(dict(text=tid,stable=stable,allow=allow,reads=num,seconds=elapsed,**risk))
            conn.close()
        out.append(dict(q=row['q'],checks=logs))
    write('stability.json',out)

if __name__=='__main__':main()
