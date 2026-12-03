"""Execute a historical Flash panel from relocated candidate SQL and database images.

Standard library only, Python 3.11+. See SOURCE_GUIDE.md for source acquisition.
Only complete executions have comparable results. The released tape independently
specifies which complete slots shared results and which slots were opaque.
"""

import argparse
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import platform
import sqlite3
import sys

from raw_capture import connection, digest, materialize, packed


HERE = Path(__file__).resolve().parent
ART = HERE.parents[1]


def jsonlines(path):
    with (gzip.open if path.suffix == '.gz' else open)(path, 'rt', encoding='utf8') as src:
        yield from map(json.loads, src)


def sources(panel, pool, db_root):
    seals = json.loads((HERE / 'cross_source/slot-sha256.json').read_text())[panel]
    image_hashes = json.loads((HERE / 'database-sha256.json').read_text())
    # The original projector assigned one-based clusters to sorted (panel, database) pairs.
    clusters = dict(enumerate(sorted(image_hashes), 1))
    tape = [row for row in jsonlines(ART / 'tapes/flash.jsonl.gz') if row['panel'] == panel]
    wanted = {str(row['id']) for row in seals}
    if len(wanted) != len(seals) or len(tape) != len(seals):
        raise ValueError('Published pool rosters disagree')

    raw = {}
    for row in jsonlines(pool):
        qid = str(row['qid'])
        if qid in wanted:
            if qid in raw:
                raise ValueError(f'Duplicate source question {qid}')
            raw[qid] = row

    verified = {}
    sql_field, db_field = ('candidates', 'db_id') if panel == 'qwen' else ('sqls', 'db')
    for seal, expected in zip(seals, tape, strict=True):
        qid = str(seal['id'])
        row = raw.get(qid)
        if row is None:
            yield qid, expected, None, None, 'missing source question'
            continue
        sqls = row[sql_field]
        if [digest(s) if isinstance(s, str) else None for s in sqls] != seal['hashes']:
            yield qid, expected, None, None, 'ordered SQL SHA-256 vector differs'
            continue
        db = row[db_field]
        db_key = f'{panel}/{db}'
        if clusters[expected['cluster']] != db_key:
            yield qid, expected, None, None, 'source database assignment differs'
            continue
        if db not in verified:
            image = db_root / (db + '.sqlite') if panel == 'omni' else db_root / db / (db + '.sqlite')
            matches = False
            if image.is_file():
                with image.open('rb') as stream:
                    matches = hashlib.file_digest(stream, 'sha256').hexdigest() == image_hashes[db_key]
            verified[db] = image if matches else None
        path = verified[db]
        yield qid, expected, sqls, path, None if path else 'missing image or database SHA-256 differs'


def observe(sqls, path):
    # An exact repeat within this question reuses its materialized result (as in the capture).
    seen = {}
    native_groups = {}
    full_groups = {}
    native, full, observations = [], [], []
    with closing(connection(path)) as db:
        for i, sql in enumerate(sqls):
            if sql not in seen:
                state, width, rows = materialize(db, sql)
                measured = {'status': state}
                native_id = full_id = None
                if state == 'ok':
                    native_id = native_groups.setdefault(frozenset(rows), i)
                    # The capture hashes repr(rows) with width. Comparing the representation
                    # directly preserves type, row sequence, column positions and multiplicity.
                    row_sequence = repr(rows)
                    full_id = full_groups.setdefault((width, row_sequence), i)
                    counts = Counter(repr(row) for row in rows)
                    measured.update(arity=width, nrows=len(rows), ordered=digest(row_sequence),
                                    bag=digest(packed([width, sorted(counts.items())])))
                seen[sql] = measured, native_id, full_id
            measured, native_id, full_id = seen[sql]
            observations.append(measured)
            native.append(native_id)
            full.append(full_id)
    return observations, native, full, len(seen)


def run(panel, pool, db_root):
    history = {r['qid']: r['slots'] for r in jsonlines(HERE / 'result-fingerprints.jsonl.gz')
               if r['panel'] == panel}
    counts = Counter(dict(enrolled_pools=0, executed_pools=0, partition_matched_pools=0,
                          ordered_slots_verified=0, distinct_sql_executions_within_pools=0,
                          complete_slots=0, opaque_slots=0, complete_slot_pairs_compared=0,
                          equal_complete_slot_pairs=0, different_complete_slot_pairs=0,
                          complete_status_differences=0, native_slot_differences=0,
                          full_pair_differences=0))
    checked_images = set()
    status_counts = Counter()
    archived_status_counts = Counter()
    fingerprint_fields = ('status', 'arity', 'nrows', 'ordered', 'bag', 'archived_ordered')
    compared = dict.fromkeys(fingerprint_fields, 0)
    changed = dict.fromkeys(fingerprint_fields, 0)
    differences = []
    questions = []
    for qid, ref, sqls, path, problem in sources(panel, pool, db_root):
        counts['enrolled_pools'] += 1
        previous = history.pop(qid)
        if [s['status'] == 'ok' for s in previous] != ref['complete']:
            raise ValueError(f'Original capture and published completion flags disagree for {qid}')
        archived_status_counts.update(s['status'] for s in previous)
        if problem:
            differences.append(dict(qid=qid, source_error=problem))
            questions.append(dict(qid=qid, slots=len(previous), source_error=problem))
            continue
        observations, native, full, executions = observe(sqls, path)
        status = [s['status'] for s in observations]
        complete = [s == 'ok' for s in status]
        checked_images.add(ref['cluster'])
        counts['executed_pools'] += 1
        counts['ordered_slots_verified'] += len(sqls)
        counts['distinct_sql_executions_within_pools'] += executions
        counts['complete_slots'] += sum(complete)
        counts['opaque_slots'] += len(sqls) - sum(complete)
        status_counts.update(status)
        changed_status = [dict(slot=i, observed=status[i], archived_complete=b)
                          for i, (a, b) in enumerate(zip(complete, ref['complete'], strict=True)) if a != b]
        changed_native = [dict(slot=i, observed=a, archived=b)
                          for i, (a, b) in enumerate(zip(native, ref['native'], strict=True)) if a != b]
        changed_pairs = []
        comparable = [i for i, ok in enumerate(complete) if ok and ref['complete'][i]]
        for i, j in itertools.combinations(comparable, 2):
            observed_equal = full[i] == full[j]
            counts['complete_slot_pairs_compared'] += 1
            counts['equal_complete_slot_pairs' if observed_equal else 'different_complete_slot_pairs'] += 1
            if observed_equal != (ref['full'][i] == ref['full'][j]):
                changed_pairs.append(dict(slots=[i, j], observed_equal=observed_equal))
        counts['complete_status_differences'] += len(changed_status)
        counts['native_slot_differences'] += len(changed_native)
        counts['full_pair_differences'] += len(changed_pairs)
        if not (changed_status or changed_native or changed_pairs):
            counts['partition_matched_pools'] += 1
        value_changes = []
        for i, (seen, old) in enumerate(zip(observations, previous, strict=True)):
            fields_changed = []
            for field in fingerprint_fields:
                new_field = 'ordered' if field == 'archived_ordered' else field
                # Opaque results have no complete value or digest to compare.
                if new_field not in seen or field not in old:
                    continue
                compared[field] += 1
                if seen[new_field] != old[field]:
                    changed[field] += 1
                    fields_changed.append(field)
            if fields_changed:
                value_changes.append(dict(slot=i, fields=fields_changed,
                                          observed_status=seen['status'], archived_status=old['status']))
        # Retain a checkable receipt even for a question with no differences.
        n = len(comparable)
        questions.append(dict(qid=qid, slots=len(sqls), executions=executions,
                              complete=sum(complete), opaque=len(sqls) - sum(complete),
                              status_counts=dict(sorted(Counter(status).items())),
                              complete_pairs=n * (n - 1) // 2,
                              completion_differences=len(changed_status),
                              native_differences=len(changed_native),
                              full_pair_differences=len(changed_pairs),
                              fingerprint_difference_slots=[r['slot'] for r in value_changes]))
        if changed_status or changed_native or changed_pairs or value_changes:
            differences.append(dict(qid=qid, completion=changed_status, native=changed_native,
                                    full_pairs=changed_pairs, fingerprint_changes=value_changes))
    if history:
        raise ValueError('Original fingerprint roster contains unenrolled questions')
    return dict(panel=panel, python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                database_images_verified=len(checked_images), **counts,
                observed_statuses=dict(sorted(status_counts.items())),
                archived_statuses=dict(sorted(archived_status_counts.items())),
                fingerprint_comparisons=compared, fingerprint_differences=changed,
                differences=differences, questions=questions)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('panel', choices=['qwen', 'omni', 'luthor'])
    parser.add_argument('pool', type=Path, help='policy.jsonl, inputs-v2.jsonl or generated pool.jsonl')
    parser.add_argument('db_root', type=Path, help='original/, omni/ or luthor/databases/')
    parser.add_argument('--output', type=Path, help='save full JSON with a record per question; print summary')
    args = parser.parse_args()
    report = run(args.panel, args.pool, args.db_root)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
        report.pop('questions')
    sys.stdout.write(json.dumps(report, indent=2) + '\n')
    raise SystemExit(int(bool(report['differences'])))
