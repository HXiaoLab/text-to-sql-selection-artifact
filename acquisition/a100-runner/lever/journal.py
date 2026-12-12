"""Atomic measurement blocks, shared stage metadata, and deterministic JSONL export."""
import json
import os
import sqlite3
import time


class Journal:
    def __init__(self, out):
        self.out = out
        self.db = sqlite3.connect(out/"checkpoint.sqlite")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS blocks(stream TEXT, key TEXT, payload TEXT, PRIMARY KEY(stream,key))")
        self.db.execute("CREATE TABLE IF NOT EXISTS provenance(stream TEXT,key TEXT,session TEXT,PRIMARY KEY(stream,key))")
        self.db.commit()
        self.started = time.monotonic()
        self.last_report = 0
        self.new = 0

    @staticmethod
    def encoded(value):
        return json.dumps(value, ensure_ascii=True, separators=(",",":"), allow_nan=False)

    def get(self, stream, key):
        row=self.db.execute("SELECT payload FROM blocks WHERE stream=? AND key=?",
                            (stream,self.encoded(key))).fetchone()
        return json.loads(row[0]) if row else None

    def add(self, stream, key, value):
        with self.db:
            self.db.execute("INSERT INTO blocks VALUES(?,?,?)",(stream,self.encoded(key),self.encoded(value)))
            self.db.execute("INSERT INTO provenance VALUES(?,?,?)",(stream,self.encoded(key),getattr(self,"session","setup")))
        self.new+=1
        now=time.monotonic()
        if now-self.last_report>=15:
            count=self.db.execute("SELECT count(*) FROM blocks WHERE stream=?",(stream,)).fetchone()[0]
            print(f"checkpoint {stream} {count}, latest {key}, session {now-self.started:.1f} s",flush=True)
            self.last_report=now

    def rows(self, stream):
        for row in self.db.execute("SELECT payload FROM blocks WHERE stream=? ORDER BY rowid",(stream,)):
            yield json.loads(row[0])

    def export(self, stream, filename, expand=lambda v:[v]):
        path=self.out/filename
        temp=path.with_suffix(path.suffix+".tmp")
        with temp.open("w") as f:
            for entry in self.rows(stream):
                for row in expand(entry):
                    f.write(self.encoded(row)+"\n")
        os.replace(temp,path)


def save(path, obj):
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(obj,ensure_ascii=True,indent=2,allow_nan=False)+"\n")
    os.replace(temp,path)
