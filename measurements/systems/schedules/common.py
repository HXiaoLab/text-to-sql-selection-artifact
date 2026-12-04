"""Deterministic archival output and paired whole-cluster intervals."""
import csv
import gzip
import importlib.util
import io
import json
from pathlib import Path
import numpy as np


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lines(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as fp:
        yield from map(json.loads, fp)


def save_csv(path, rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = buf.getvalue().encode()
    path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)


def intervals(rows, cluster, fields):
    ids = sorted({str(row[cluster]) for row in rows})
    indexes = {x:i for i,x in enumerate(ids)}
    grouped = np.zeros((len(ids), len(fields)+1), dtype=np.int64)
    for row in rows:
        grouped[indexes[str(row[cluster])]] += [1, *[row[f] for f in fields]]
    draws = []
    rng = np.random.default_rng(20261204)
    for start in range(0, 10000, 200):
        w = rng.multinomial(len(ids), np.ones(len(ids))/len(ids), size=200)
        sample = w @ grouped
        draws.append(100*sample[:,1:]/sample[:,:1])
    quantiles = np.percentile(np.concatenate(draws), [2.5,97.5], axis=0)
    return {f:(round(float(lo),5),round(float(hi),5)) for f,(lo,hi) in zip(fields, quantiles.T)}
