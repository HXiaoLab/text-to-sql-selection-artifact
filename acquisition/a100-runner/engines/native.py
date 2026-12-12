"""A100 singleton LEVER services against privately initialized PostgreSQL and DuckDB."""
from collections import defaultdict
from contextlib import contextmanager
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import tempfile
from time import perf_counter_ns as now, process_time_ns
from types import SimpleNamespace

from assets import DATA, bird_data, bird_image, decoded, digest, spider_images, write_record
import policy


def postgres_tools():
    """Prefer a complete system server installation; the pgserver wheel includes one."""
    from importlib.util import find_spec
    candidates = []
    config = shutil.which("pg_config")
    if config:
        query = subprocess.run([config, "--bindir"], text=True, capture_output=True)
        if query.returncode == 0:
            candidates.append((Path(query.stdout.strip()), None))
    ctl = shutil.which("pg_ctl")
    if ctl:
        candidates.append((Path(ctl).resolve().parent, None))
    spec = find_spec("pgserver")
    if spec and spec.submodule_search_locations:
        bundled = Path(next(iter(spec.submodule_search_locations)))/"pginstall"
        candidates.append((bundled/"bin", bundled))
    for bindir, bundled in candidates:
        if all(os.access(bindir/n,os.X_OK) and (bindir/n).is_file() for n in ("pg_ctl","initdb","postgres")):
            return bindir, bundled
    raise RuntimeError("Install the PostgreSQL server tools or the bundled pgserver wheel")


def postgres_env(bundled):
    env = {k:v for k,v in os.environ.items() if not k.startswith("PG")}
    if bundled and (bundled/"lib").is_dir():
        env["LD_LIBRARY_PATH"] = str(bundled/"lib")+os.pathsep+env.get("LD_LIBRARY_PATH","")
    return env


def postgres_version():
    bindir, bundled = postgres_tools()
    return subprocess.check_output([str(bindir/"initdb"),"--version"], text=True,env=postgres_env(bundled)).strip()


@contextmanager
def cluster():
    import psycopg
    from psycopg.conninfo import make_conninfo
    bindir, bundled = postgres_tools()
    with tempfile.TemporaryDirectory(prefix="a100-pg-", dir="/tmp") as tmp:
        root = Path(tmp)
        child = {}
        if os.geteuid() == 0:
            # Linux workers often launch jobs as root with no postgres OS account.
            try:
                user = pwd.getpwnam("postgres")
            except KeyError:
                user = pwd.getpwnam("nobody")
            os.chown(root, user.pw_uid, user.pw_gid)
            child = dict(user=user.pw_uid,group=user.pw_gid,extra_groups=[])
            if bundled:
                # A root-owned venv may lie underneath /root; expose binaries only inside this private temp dir.
                relocated = root/"pginstall"
                shutil.copytree(bundled,relocated,symlinks=True)
                bundled, bindir = relocated, relocated/"bin"
        pg_ctl, initdb = str(bindir/"pg_ctl"),str(bindir/"initdb")
        base = root/"cluster"
        init = [initdb, "-D", str(base), "-A", "trust", "--locale=C", "-E", "UTF8", "-U", "research_owner"]
        env = postgres_env(bundled)
        if bundled:
            for share in (bundled/"share/postgresql",bundled/"share"):
                if (share/"postgres.bki").is_file():
                    init.extend(["-L",str(share)])
                    break
        subprocess.run(init, check=True, env=env, stdout=subprocess.DEVNULL,**child)
        ctl = [pg_ctl, "-D", str(base), "-w"]
        options = (f"-h '' -k {root} -p 5432 -c shared_buffers=128MB -c fsync=off "
                   "-c wal_level=minimal -c max_wal_senders=0 -c max_parallel_workers_per_gather=0 -c jit=off")
        subprocess.run(ctl + ["-l", str(root/"pg.log"), "-o", options, "start"],
                       check=True, env=env, stdout=subprocess.DEVNULL,**child)
        try:
            dsn = dict(host=str(root), port=5432, user="research_owner")
            with psycopg.connect(**dsn, dbname="postgres", autocommit=True) as conn:
                actual = conn.execute("SHOW data_directory").fetchone()[0]
                if Path(actual).resolve() != base.resolve():
                    raise RuntimeError("Unexpected database directory")
                conn.execute("CREATE DATABASE research_native")
            yield make_conninfo(**dsn, dbname="research_native")
        finally:
            subprocess.run(ctl + ["stop", "-m", "fast"], check=True, env=env, stdout=subprocess.DEVNULL,**child)


def identity(cert):
    return {k: cert[k] for k in ("status", "arity", "rows", "ordered") if k in cert}


def equivalent(slots, winner, pick, certs):
    left, right = [policy.sha(slots[i]["sql"].encode()) for i in (winner, pick)]
    exact = left == right
    return exact, exact or (certs[left]["status"] == "ok" and identity(certs[left]) == identity(certs[right]))


def all_scores(pool, scorer):
    records = []
    scores = {}
    for q in pool:
        slots = []
        for s in q["slots"]:
            sig = policy.sha(policy.serial(s["token"]))
            if sig not in scores:
                scores[sig] = scorer.one(s["token"])
            logp = scores[sig]
            slots.append(dict(literal=policy.sha(s["sql"].encode()), token=sig, prior=s["prior"],
                              logp=logp, final=policy.f32(s["prior"]+logp)))
        winner = max(range(len(slots)), key=lambda j:(slots[j]["final"], -j))
        records.append(dict(id=q["id"], db=q["db"], slots=slots, winner=winner))
    return records


def measured_capture(sql, eng, translations):
    start = now()
    reason = policy.guard(sql)
    target, route = translations[sql]
    if reason or target is None:
        c, execute, encode, size = {"status": reason or route}, 0, 0, 0
        purchased = 0
    else:
        c, execute, encode, size = eng.capture(target)
        purchased = 1
    return dict(**c, route=route, executed=purchased, bytes=size, sql_fetch_ns=execute,
                hash_ns=encode, ns=now()-start)


def run_service(q, arm, eng, translations, scorer):
    start, cpu = now(), process_time_ns()
    reads, calls = [], []
    slots = q["slots"]
    texts = [s["sql"] for s in slots]
    keys = [policy.cert_key(q["db"], t) for t in texts]
    def acquire(key, state, unused, j):
        read = measured_capture(key[-1], eng, translations)
        state.certs[key] = identity(read)
        reads.append(dict(slot=j, literal=policy.sha(key[-1].encode()), **read))
        return reads[-1]

    def score(ids):
        begin = now()
        values, forward, wait, _ = scorer.score([ids])
        calls.append(dict(token=policy.sha(policy.serial(ids)), length=len(ids), logp=values[0],
                          forward_ns=forward, queue_ns=wait, ns=now()-begin))
        return values[0]

    policy.acquire = acquire
    selected, _, _, _, gates, literal_only = policy.solve(
        arm, texts, [s["preview"] for s in slots], [s["prior"] for s in slots],
        [tuple(s["token"]) for s in slots], keys, policy.State(), None, score)
    end = now()
    return dict(id=q["id"], db=q["db"], arm=arm, start_ns=start, end_ns=end, ns=end-start,
                client_process_cpu_ns=process_time_ns()-cpu, slot=selected, literal_only=literal_only,
                literal=policy.sha(texts[selected].encode()), gates=gates, reads=reads, scores=calls)


def inspect_import(record, expected):
    result = {}
    for name, table in record["tables"].items():
        result[name.lower()] = dict(columns=table["columns"], types=table["types"], rows=table["rows"],
            indexes=sorted([k["columns"], k["unique"]] for k in table["indexes"]))
    if result != expected:
        raise RuntimeError(f"Native table, count, column type or index mismatch for {record['db']}")


def backend_cpu(conn):
    """Linux PostgreSQL backend user+system CPU ticks; DuckDB is inside the client process."""
    if not hasattr(conn, "info"):
        return None
    path = Path(f"/proc/{conn.info.backend_pid}/stat")
    try:
        # Field numbers 14 and 15 after the parenthesized comm field.
        suffix = path.read_text().rsplit(")", 1)[1].split()
        return sum(map(int, suffix[11:13])) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, KeyError):
        return None


def experiment(out, suite, db, questions, image, pins, expected, scorer, dsn, profile, offset, progress=None):
    from convert import load, ident
    from engine import Engine, translated
    import psycopg
    root = out/suite/db
    root.mkdir(parents=True, exist_ok=True)
    reps = 2 if profile == "full" else 1
    cells = [("pg","duck"), ("duck","pg")][:reps]
    names = [root/f"{kind}-{rep}.json.gz" for rep, order in enumerate(cells) for kind in order]
    if all(p.is_file() for p in names):
        for p in names:
            r = decoded(p)
            if len(r["services"]) != len(questions)*3 or len(r["references"]) != len(questions):
                raise ValueError("Incomplete existing native cell")
        if progress:
            progress(len(names), f"{suite}/{db} (already complete)")
        return
    oracle_path = root/"oracle.json.gz"
    if not oracle_path.exists():
        write_record(oracle_path, all_scores(questions, scorer))
    oracle = {q["id"]:q for q in decoded(oracle_path)}
    codes = {k:{s["sql"]:translated(s["sql"], k) for q in questions for s in q["slots"]} for k in ["pg","duck"]}
    with tempfile.TemporaryDirectory(prefix="a100-duck-") as tmp:
        work = Path(tmp)
        load(SimpleNamespace(image=image, work=work, report=work/"import.json", pins=pins, dsn=dsn))
        imported = decoded(work/"import.json")
        inspect_import(imported, expected)
        write_record(root/"import.json.gz", imported)
        for rep, order in enumerate(cells):
            for kind in order:
                dest = root/f"{kind}-{rep}.json.gz"
                if dest.exists():
                    if progress:
                        progress(1, f"{suite}/{db}/{kind}/{rep} (already complete)")
                    continue
                eng = Engine(kind, work, db, 1, dsn)
                try:
                    refs, rows = {}, []
                    for q in questions:
                        texts = dict.fromkeys(s["sql"] for s in q["slots"])
                        refs[q["id"]] = {policy.sha(t.encode()):measured_capture(t, eng, codes[kind]) for t in texts}
                    pre = backend_cpu(eng.c)
                    def memory(pid):
                        try:
                            lines = Path(f"/proc/{pid}/status").read_text().splitlines()
                            return {k:int(v.split()[0]) for k,v in (line.split(":",1) for line in lines)
                                    if k in ("VmRSS","VmHWM")}
                        except OSError:
                            return {}
                    mem_before = memory(os.getpid())
                    backend_pid = getattr(getattr(eng.c,"info",None),"backend_pid",None)
                    pg_mem_before = memory(backend_pid) if backend_pid else {}
                    for pos,q in enumerate(questions):
                        arms = ["R","S","U"]
                        rotation = (offset+pos)%3
                        arms = arms[rotation:]+arms[:rotation]
                        for arm in (reversed(arms) if rep else arms):
                            row = run_service(q, arm, eng, codes[kind], scorer)
                            winner = oracle[q["id"]]["winner"]
                            row["exact"], row["same_result"] = equivalent(q["slots"], winner, row["slot"], refs[q["id"]])
                            row["oracle_winner"] = winner
                            rows.append(row)
                    post = backend_cpu(eng.c)
                    write_record(dest, dict(suite=suite, engine=kind, rep=rep, scale=1, references=refs, services=rows,
                        pg_backend_cpu_seconds=post-pre if pre is not None and post is not None else None,
                        client_memory_kib_before=mem_before,client_memory_kib_after=memory(os.getpid()),
                        pg_memory_kib_before=pg_mem_before,pg_memory_kib_after=memory(backend_pid) if backend_pid else {}))
                finally:
                    eng.close()
                if progress:
                    progress(1, f"{suite}/{db}/{kind}/{rep}")
        # The only cluster in this function is initialized within this process.
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute("DROP SCHEMA " + ident(db.lower()) + " CASCADE")


def run(args, scorer, spider):
    import psycopg
    expected = decoded(DATA/"import-spec.json.gz")
    bird, pins = bird_data()
    if args.profile == "smoke":
        spider = spider[:1]
        bird = [next(q for q in bird if q["db"] == "superhero")]
    images = decoded(DATA/"spider-images.json")
    by_length = {len(s["token"]):s["token"] for q in spider+bird for s in q["slots"]}
    for n in sorted(by_length):
        scorer.one(by_length[n])
    total = (len({q["db"] for q in spider})+len({q["db"] for q in bird})) * (4 if args.profile=="full" else 2)
    completed = 0
    def progress(increment, label):
        nonlocal completed
        completed += increment
        print(f"Native database progress {completed}/{total} blocks · {label}",flush=True)

    totals = {}
    with cluster() as dsn, spider_images(q["db"] for q in spider) as unpacked:
        with psycopg.connect(dsn) as c:
            pg_version = c.execute("SHOW server_version").fetchone()[0]
        for suite,pool in [("spider",spider),("bird",bird)]:
            by_db = defaultdict(list)
            for q in pool:
                by_db[q["db"]].append(q)
            offset = 0
            for db, questions in by_db.items():
                image = unpacked/(db+".sqlite") if suite == "spider" else bird_image(db,pins)
                pin = dict(bytes=image.stat().st_size, sha256=images[db]) if suite=="spider" else pins[db]
                experiment(args.output, suite, db, questions, image, pin, expected[suite][db],
                           scorer, dsn, args.profile, offset if suite=="spider" else 0, progress)
                offset += len(questions)
            records = [decoded(p) for db in by_db for k in ("pg","duck") for p in sorted((args.output/suite/db).glob(k+"-*.json.gz"))]
            rows = [r for cell in records for r in cell["services"]]
            checks = sum(r["same_result"] and (r["arm"]!="R" or r["exact"]) for r in rows)
            totals[suite] = dict(questions=len(pool), databases=len(by_db), services=len(rows), matches=checks)
    return dict(status="completed", totals=totals, native_engines=dict(postgresql=pg_version,
        duckdb=version("duckdb"), psycopg=version("psycopg"), sqlglot=version("sqlglot")),
        sqlite=sqlite3.sqlite_version, topology="database and FP32 singleton verifier on worker")
