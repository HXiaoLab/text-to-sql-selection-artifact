"""Certificate-only SQLite store and the source-order upper-bound controller."""
from collections import defaultdict
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
import sqlite3
import struct
import time

from native_helpers import unordered_limit
from scoring import f32, ulp32

VOLATILE = re.compile(r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?|changes|total_changes|last_insert_rowid)\b|['"](?:now|localtime|utc)['"]|\b(?:datetime|date|time|julianday|unixepoch|timediff)\s*\(\s*\)""", re.I)
CONFIG = "immutable-ordered-v1"

def serial(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode()

def elapsed(since):
    return (time.perf_counter_ns() - since) / 1e6

def sha(data):
    return hashlib.sha256(data).hexdigest()

class SQLText(bytes):
    """Raw SQLite TEXT bytes, distinguished from BLOB."""

def guard(sql):
    if VOLATILE.search(sql):
        return "volatile"
    if unordered_limit(sql):
        return "unordered_limit"
    return None

def capture(sql, conn):
    """Hash a fully materialized ordered sequence of typed self-delimiting values."""
    start = time.monotonic()
    reason = guard(sql)
    metrics = dict(executed=0, rows=0, cells=0, material_bytes=0, types=[0]*5)
    if reason:
        return {"status":reason}, metrics
    metrics["executed"] = 1
    conn.set_progress_handler(lambda: time.monotonic() - start > 2, 1000)
    try:
        cursor = conn.execute(sql)
        if cursor.description is None:
            return {"status":"error"}, metrics
        arity = len(cursor.description)
        hasher = hashlib.sha256(struct.pack(">I", arity))
        for row in cursor:
            if metrics["rows"] >= 200000 or time.monotonic()-start > 2:
                return {"status":"cap"}, metrics
            buf = bytearray()
            for value in row:
                if value is None:
                    kind, raw = 0, b""
                elif type(value) is int:
                    kind, raw = 1, struct.pack(">q", value)
                elif type(value) is float:
                    kind, raw = 2, struct.pack(">d", value)
                elif isinstance(value, SQLText):
                    kind, raw = 3, value
                elif type(value) is bytes:
                    kind, raw = 4, value
                else:
                    raise TypeError(type(value))
                buf.extend(struct.pack(">BI", kind, len(raw)))
                buf.extend(raw)
                metrics["types"][kind] += 1
            hasher.update(buf)
            metrics["rows"] += 1
            metrics["cells"] += len(row)
            metrics["material_bytes"] += len(buf)
        return {"status":"ok", "arity":arity, "rows":metrics["rows"], "ordered":hasher.hexdigest()}, metrics
    except sqlite3.Error as error:
        return {"status":"timeout" if "interrupt" in str(error).lower() else "error"}, metrics
    finally:
        conn.set_progress_handler(None, 0)

@dataclass
class State:
    certs: dict = field(default_factory=dict)
    scores: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)

def cert_key(image, sql):
    return (CONFIG, image, sql)

def selected_partial(k):
    return hashlib.sha256(b"jan-payback-v1"+serial(k)).digest()[0] < 128

def acquire(key, state, conn, slot):
    begin = time.perf_counter_ns()
    certificate, work = capture(key[-1], conn)
    blob = serial(certificate)
    state.certs[key] = certificate
    return dict(slot=slot, status=certificate["status"], entry_bytes=len(serial(key))+len(blob),
                value_bytes=len(blob), ms=elapsed(begin), **work)

def solve(arm, texts, previews, priors, tokens, keys, state, conn, one, acquire_group=None):
    by_token = defaultdict(list)
    for j, ids in enumerate(tokens):
        by_token[ids].append(j)
    ordered = sorted(range(len(texts)), key=lambda j:-priors[j])
    capture_log, forward_log, hits = [], [], []
    if arm == "U":
        if acquire_group is None:
            for j,k in enumerate(keys):
                if k not in state.certs:
                    capture_log.append(acquire(k,state,conn,j))
        else:
            missing = {}
            for j, key in enumerate(keys):
                if key not in state.certs:
                    missing.setdefault(key, j)
            capture_log.extend(acquire_group(missing, state, conn))
    observed = {}
    for ids, positions in by_token.items():
        if ids in state.scores:
            hits.append(positions[0])
            for j in positions:
                observed[j] = f32(priors[j]+state.scores[ids])

    def identity(j):
        rec = state.certs.get(keys[j]) if arm != "R" else None
        return ("result",rec["ordered"]) if rec and rec["status"]=="ok" else ("literal",texts[j])
    gates = defaultdict(int)
    while True:
        incumbent = max(observed,key=lambda j:(observed[j],-j)) if observed else None
        floor = (observed[incumbent], -incumbent) if observed else (-math.inf,-len(keys))
        viable = [] if incumbent is None else [incumbent]
        for members in by_token.values():
            if members[0] in observed:
                continue
            top = max(priors[j] for j in members)
            eps = 2*ulp32(max(abs(floor[0]),abs(top))) if observed else math.inf
            earlier = -math.inf
            for j in members:
                if priors[j]>earlier and top-priors[j]<=eps and (priors[j],-j)>floor:
                    viable.append(j)
                earlier = max(earlier,priors[j])
        output=min(viable)
        literal_only=all(texts[j]==texts[output] for j in viable)
        if literal_only or all(identity(j)==identity(output) for j in viable):
            break
        if arm=="S":
            distinct={}
            for j in sorted(viable):
                distinct.setdefault(keys[j], j)
            missing=[j for k,j in distinct.items() if k not in state.certs]
            existing=[identity(j) for k,j in distinct.items() if k in state.certs]
            if not missing:
                gates["no_missing"]+=1
            elif len(missing)>2-len(capture_log):
                gates["cap"]+=1
            elif any(previews[j] is None or previews[j]!=previews[output] for j in distinct.values()):
                gates["preview"]+=1
            elif len(set(existing))>1 or any(a[0]=="literal" for a in existing):
                gates["known_conflict"]+=1
            elif any(guard(texts[j]) for j in missing):
                gates["guard"]+=1
            else:
                gates["eligible"]+=1
                if acquire_group is None:
                    for j in missing:
                        capture_log.append(acquire(keys[j],state,conn,j))
                else:
                    capture_log.extend(acquire_group({keys[j]: j for j in missing}, state, conn))
                if all(identity(j)==identity(output) for j in viable):
                    gates["closed"]+=1
                    break
                gates["fallback"]+=1
        j=next(j for j in ordered if j not in observed)
        start=time.perf_counter_ns()
        val=one(tokens[j])
        forward_log.append(dict(slot=j,logp=val,ms=elapsed(start)))
        state.scores[tokens[j]]=val
        for m in by_token[tokens[j]]:
            observed[m]=f32(priors[m]+val)
    return output, forward_log, capture_log, hits, dict(gates), literal_only
