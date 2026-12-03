"""Project author-released original draws without exposing reference SQL to selectors."""
import argparse
import hashlib
import json
import struct
import time
from pathlib import Path
from urllib.request import Request, urlopen
import zipfile
import zlib

DIR = Path.cwd()
META = Path(__file__).with_name("inputs.json")
OMNI = "https://drive.usercontent.google.com/download?id=1Mj6uNQxg-eghNK3-u7Zr0Z7iVuQKSgmz&export=download&confirm=t"
YALE = "https://drive.usercontent.google.com/download?export=download&confirm=t&id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J"
YHASH = "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"
SIZE = 83113469


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(start, length):
    end = start + length - 1
    for attempt in range(4):
        try:
            req = Request(OMNI + f"&block={start}-{end}", headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
            with urlopen(req, timeout=45) as response:
                assert response.getheader("Content-Range") == f"bytes {start}-{end}/{SIZE}"
                body = response.read()
                assert len(body) == length
                return body
        except OSError:
            if attempt == 3:
                raise
            time.sleep(attempt + 1)


def directory():
    central = fetch(SIZE - 65536, 65536)
    i = central.find(b"PK\x01\x02")
    members = {}
    while i >= 0:
        fields = struct.unpack_from("<4s6H3I5H2I", central, i)
        p = 46 + i
        name = central[p:p+fields[10]].decode()
        members[name] = (fields[-1], fields[8], fields[9], fields[7])
        i = central.find(b"PK\x01\x02", p + sum(fields[10:13]))
    return members


def get_member(record):
    offset, length, rawlen, crc = record
    # HFS local headers can carry variable extended attributes; read them and the payload together.
    block = fetch(offset, length + 512)
    f = struct.unpack_from("<4s5H3I2H", block)
    assert f[0] == b"PK\x03\x04" and f[3] == 8
    pos = 30 + f[-2] + f[-1]
    raw = zlib.decompress(block[pos:pos + length], -15)
    assert len(raw) == rawlen and zlib.crc32(raw) == crc
    return raw


def dumps(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def prepare(bundle, pin=False):
    DIR.mkdir(parents=True, exist_ok=True)
    if not bundle.exists():
        with urlopen(YALE, timeout=90) as r, bundle.open("wb") as f:
            while chunk := r.read(1024 * 1024):
                f.write(chunk)
    with bundle.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == YHASH
    with zipfile.ZipFile(bundle) as z:
        info = json.loads(z.read("spider_data/test.json"))
        dbs = sorted({r["db_id"] for r in info}, key=lambda n: sha(n.encode()))
        assert len(info) == 2147 and len(dbs) == 40
        sqlitedir = DIR / "db"
        sqlitedir.mkdir(exist_ok=True)
        for db in dbs:
            (sqlitedir / f"{db}.sqlite").write_bytes(z.read(f"spider_data/test_database/{db}/{db}.sqlite"))
    splits = {db: "engineering" if n < 10 else "primary" if n < 25 else "confirm" for n, db in enumerate(dbs)}
    data = {"yale_sha256": YHASH, "archive_bytes": SIZE, "split": splits, "members": {}, "projections": {},
            "unique_db_question": len({(x['db_id'],x['question']) for x in info}),
            "unique_normalized_db_question": len({(x['db_id'],' '.join(x['question'].lower().split())) for x in info})}
    members = directory()
    for size in [7, 14, 32]:
        source = {}
        for k, fname in [("sampling", "sampling_.json"), ("vote", "sampling__pred_major_voting_sqls.json"),
                         ("greedy", "greedy_search__pred_greedy_search_sqls.json")]:
            name = f"OmniSQL_eval_results/OmniSQL-{size}B_test_spider/{fname}"
            raw = get_member(members[name])
            data["members"][name] = {"sha256": sha(raw), "compressed": members[name][1], "size": len(raw)}
            source[k] = json.loads(raw)
            assert len(source[k]) == len(info)
        with (DIR / f"omni{size}.jsonl").open("w") as f:
            for i, (r, y) in enumerate(zip(source['sampling'], info)):
                q = r["input_seq"].split("\nQuestion:\n")[1].split("\n\nInstructions:\n")[0]
                assert q == y['question'], (i, q, y['question'])
                assert len(r["pred_sqls"]) == 8 and all(isinstance(s,str) and s.strip() for s in r["pred_sqls"])
                f.write(dumps(dict(id=i, db=y['db_id'], split=splits[y['db_id']], q=q, samples=r['pred_sqls'])) + "\n")
        # Physically separate comparator and labelled data from the candidate-only files.
        (DIR / f"author{size}.json").write_text(dumps({k:source[k] for k in ['vote','greedy']}))
        data['projections'][str(size)] = sha((DIR/f"omni{size}.jsonl").read_bytes())
    (DIR/"reference.json").write_text(dumps([y["query"] for y in info]))
    if pin:
        META.write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
    else:
        assert data == json.loads(META.read_text())
    print("verified",len(info),"rows x 3 size-specific pools and",len(dbs),"originals")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--yale", type=Path, default=DIR/"spider_data.zip")
    p.add_argument("--pin", action="store_true")
    a = p.parse_args()
    prepare(a.yale, a.pin)
