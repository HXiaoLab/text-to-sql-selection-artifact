"""Read-only SQLite source-preview routine."""
import sqlite3
import time


def open_db(path):
    conn=sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.text_factory=lambda b:b.decode("utf-8","replace")
    safe={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
    conn.set_authorizer(lambda action,a,b,db,t:sqlite3.SQLITE_OK if action in safe and
                        not(action==sqlite3.SQLITE_FUNCTION and str(b).lower() in {"load_extension","readfile","writefile"})
                        else sqlite3.SQLITE_DENY)
    return conn


def query(c,stmt,limit):
    start=time.monotonic()
    c.set_progress_handler(lambda: time.monotonic()-start>limit,1000)
    try:
        cur=c.execute(stmt)
        if not cur.description: return "error",None,None
        cols=[d[0] for d in cur.description]; rows=[]
        for row in cur:
            if len(rows)>=200000 or time.monotonic()-start>limit: return "cap",None,None
            rows.append(row)
        return "ok",cols,rows
    except sqlite3.Error as e:
        return ("cap" if 'interrupt' in str(e) else "error"),None,None
    finally:
        c.set_progress_handler(None,0)
