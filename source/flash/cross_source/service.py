"""Read-only candidate service. The controller only sees the return value of paid actions."""
from contextlib import closing
from collections import defaultdict
import json
from pathlib import Path
import sqlite3
from time import perf_counter_ns, monotonic

from model import digest, milliseconds

TASK = ("Task Overview:\nYou are a data science expert. Below, you are provided with a database schema, "
        "a natural language question, a candidate SQL query and the result of executing it. Your task is "
        "to decide whether the candidate SQL query answers the question correctly.\n\nDatabase Engine:\nSQLite\n\n")
ENDING = ("Does the candidate SQL query answer the question correctly, returning exactly the requested "
          "information? Answer with one word: Yes or No.")


def connection(path):
    con = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
    con.execute('PRAGMA query_only=ON')
    con.execute('PRAGMA trusted_schema=OFF')
    con.text_factory = lambda b: b.decode('utf-8', 'replace')
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    def authorize(action, a, b, database, trigger):
        if action not in allowed or (action == sqlite3.SQLITE_FUNCTION and str(b).lower() in {'load_extension', 'readfile', 'writefile'}):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    con.set_authorizer(authorize)
    return con


def schema_text(con):
    blocks = []
    for name, ddl in con.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name"):
        quoted = '"' + name.replace('"', '""') + '"'
        rows = con.execute('SELECT * FROM ' + quoted + ' LIMIT 3').fetchall()
        blocks.append(ddl + '\n/* 3 example rows:\n' + '\n'.join(map(repr, rows)) + '\n*/')
    return '\n\n'.join(blocks)


def read_result(con, sql):
    start = monotonic()
    con.set_progress_handler(lambda: monotonic() - start > 30, 2000)
    rows, preview, count = set(), [], 0
    try:
        cursor = con.execute(sql)
        if cursor.description is None:
            return None, [], 0, 'error'
        for row in cursor:
            if count >= 200_000 or monotonic() - start > 30:
                return None, [], 0, 'cap'
            if len(preview) < 5:
                preview.append(row)
            rows.add(row)
            count += 1
        return frozenset(rows), preview, count, 'ok'
    except sqlite3.Error as error:
        return None, [], 0, 'wall' if 'interrupt' in str(error) else 'error'
    finally:
        con.set_progress_handler(None, 0)


def schema_question(ddl, q):
    text = ('Database Schema:\n' + ddl + "\nThis schema describes the database's structure, including tables, "
            'columns, primary keys, foreign keys, and any relevant relationships or constraints.\n\nQuestion:\n' + q['question'])
    if q.get('evidence'):
        text += '\n\nHint: ' + q['evidence']
    return text


class Request:
    def __init__(self, q, model, cache_key=lambda x: x, schema_builder=None):
        self.q, self.model, self.cache_key = q, model, cache_key
        self.schema_builder = schema_builder
        self.con = connection(q['db_path'])
        self.hits, self.reads, self.batches = {}, [], []
        self.timings = defaultdict(float)
        self.common_ids = self.prompt_base = self.prefix = None

    def execute(self, slot):
        start = perf_counter_ns()
        sql = self.q['sqls'][slot]
        key = self.cache_key(sql)
        if key in self.hits:
            raise ValueError(f'duplicate paid execution for slot {slot}')
        value = read_result(self.con, sql)
        self.hits[key] = value
        dt = milliseconds(start)
        self.reads.append(dict(slot=slot, status=value[3], nrows=value[2], ms=dt))
        self.timings['sql_ms'] += dt
        return value[0]

    def prepare(self):
        start = perf_counter_ns()
        if self.schema_builder:
            ddl = self.schema_builder(self.con, self.q)
        else:
            ddl = schema_text(self.con)
        self.prompt_base = TASK + schema_question(ddl, self.q) + '\n\nCandidate SQL:\n```sql\n'
        self.timings['schema_ms'] += milliseconds(start)
        start = perf_counter_ns()
        # A punctuation/newline boundary preceding any SQL text. Use a cheap dummy suffix to
        # obtain the chat prefix, retaining only tokens through a stable pre-candidate boundary.
        chat = self.model.tokenizer.apply_chat_template([{'role': 'user', 'content': self.prompt_base + 'SELECT 1'}],
                                                        tokenize=False, add_generation_prompt=True, enable_thinking=False)
        raw = chat[:chat.index(self.prompt_base) + len(self.prompt_base)]
        self.common_ids = self.model.tokenizer.encode(raw, add_special_tokens=False)[:-4]
        self.timings['token_ms'] += milliseconds(start)
        start = perf_counter_ns()
        self.prefix = self.model.prefill(self.common_ids)
        self.timings['prefix_ms'] += milliseconds(start)

    def score_batch(self, slots):
        if self.prefix is None:
            self.prepare()
        start = perf_counter_ns()
        seqs, records = [], []
        for slot in slots:
            sql = self.q['sqls'][slot]
            rows, preview, count, status = self.hits[self.cache_key(sql)]
            assert rows is not None and status == 'ok', 'scoring needs successful paid read'
            sample = '\n'.join(map(repr, preview))
            prompt = f'{self.prompt_base}{sql}\n```\n\nExecution result ({count} rows, first 5 shown):\n{sample}\n\n{ENDING}'
            ids = self.model.tokens(prompt)
            assert ids[:len(self.common_ids)] == self.common_ids
            seqs.append(ids[len(self.common_ids):])
            records.append(dict(slot=slot, nrows=count, preview_sha=digest(sample), prompt_sha=digest(prompt), tokens=len(ids)))
        self.timings['token_ms'] += milliseconds(start)
        start = perf_counter_ns()
        pairs = self.model.suffix(self.prefix, seqs)
        elapsed = milliseconds(start)
        self.timings['forward_ms'] += elapsed
        for rec, (a, b, p) in zip(records, pairs):
            rec.update(yes_logit=a, no_logit=b, p_yes=p)
        self.batches.append(dict(reps=records, ms=elapsed, prefix_tokens=len(self.common_ids)))
        return [r['p_yes'] for r in records]

    def close(self):
        self.con.close()


def exhaustive(q, model, schema_builder=None):
    req = Request(q, model, schema_builder=schema_builder)
    groups = {}
    statuses = []
    for slot, sql in enumerate(q['sqls']):
        key = req.hits[sql][0] if sql in req.hits else req.execute(slot)
        statuses.append(req.hits[sql][3])
        if key is not None:
            groups.setdefault(key, []).append(slot)
    records = []
    for slots in groups.values():
        slot = slots[0]
        rec = dict(slot=slot, slots=slots, p_yes=None)
        if len(groups) > 1:
            req.score_batch([slot])
            rec.update(req.batches[-1]['reps'][0])
        records.append(rec)
    win = max(records, key=lambda r: (len(r['slots']) * (1 if r['p_yes'] is None else r['p_yes']),
                                      len(r['slots']), -r['slot']))['slot'] if records else 0
    req.close()
    return dict(source=q.get('source', ''), db=q['db'], qid=q['qid'], groups=records, statuses=statuses, slot=win)
