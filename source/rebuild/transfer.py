"""Recover all 2,500 DPC transfer inputs, with optional CPU scoring and gold checks."""
import argparse
from collections import Counter
from contextlib import ExitStack, closing
import gzip
import json
from math import log
from pathlib import Path
import re
import struct

from build import ART, PINS, check, fetch, packed, sha
from read_sqlite import open_db, query


def reconstruct_clock(db, sql):
    # One representative time that reproduces the originally rounded display.
    # The matching input digest identifies the verifier tokens only.
    static, count = re.subn(r"julianday\('now'\)", "0.0", sql, flags=re.I)
    assert count == 1
    cur = db.execute(static)
    base = cur.fetchmany(5)
    julian = 2440587.5 + 1796364069250 / 86400000.
    return [x[0] for x in cur.description], [(a, b, julian + c) for a, b, c in base]


def load_model(directory):
    import torch
    from transformers import T5ForConditionalGeneration
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    model = T5ForConditionalGeneration.from_pretrained(directory, local_files_only=True).float().eval().to("cpu")

    @torch.inference_mode()
    def score(ids):
        vec = torch.tensor([ids], dtype=torch.long)
        pred = model(input_ids=vec, attention_mask=torch.ones_like(vec),
                     decoder_input_ids=torch.zeros((1, 1), dtype=torch.long), use_cache=False)
        return pred.logits[0, 0, [150, 4273]].float().log_softmax(-1)[1].item()
    return score


def main():
    import pandas as pd
    from transformers import AutoTokenizer
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--score", action="store_true", help="Run the original FP32 CPU scorer")
    parser.add_argument("--judges-only", action="store_true", help="Restrict to 132 common judge questions")
    parser.add_argument("--gold", action="store_true", help="Re-execute the reference SQL and compare row sets")
    parser.add_argument("--fetch", action="store_true", help="Fetch missing model and text inputs, excluding Mini-Dev databases")
    args = parser.parse_args()
    work = args.work.resolve()
    if not __debug__ or work.is_relative_to(ART):
        parser.error("Enable assertions and use a private workspace outside the distribution.")
    src = work / "source"
    for key in ("annotations", "candidates"):
        fetch(src / (key + ".json"), PINS[key], args.fetch)
    for filename, spec in PINS["tokenizer"].items():
        fetch(src / "model" / filename, spec, args.fetch)
    for filename, digest in PINS["transfer"]["images"].items():
        check(src / "mini-db" / filename, digest)
    questions = json.loads((src / "annotations.json").read_bytes())
    draws = json.loads((src / "candidates.json").read_bytes())
    token = AutoTokenizer.from_pretrained(src / "model", local_files_only=True, use_fast=True)
    assert [token.encode(s, add_special_tokens=False)[0] for s in ("no", "yes")] == [150, 4273]
    if args.score:
        fetch(src / "model/pytorch_model.bin", PINS["checkpoint"], args.fetch)
        score = load_model(src / "model")
    tape = ART / "schedules/bird-transfer.jsonl.gz"
    with gzip.open(tape, "rt") as f:
        frozen = {row["id"]: row for row in map(json.loads, f)}
    assert len(draws) == len(questions) == len(frozen) == 500
    assert set(map(str, frozen)) == set(draws) == {str(row["question_id"]) for row in questions}
    judges = json.loads(gzip.decompress((ART / "a100/judges/pools.json.gz").read_bytes()))
    assert len(judges) == 132
    for qid, pool in judges.items():
        literals = {slot["sha"]: slot for slot in frozen[int(qid)]["slots"]}
        assert pool["ex"] == [slot["ex"] for slot in literals.values()]
        assert pool["success"] == [int(slot["status"] == "ok") for slot in literals.values()]
    if args.judges_only:
        questions = [q for q in questions if str(q["question_id"]) in judges]
    counts = Counter()
    worst = 0.
    with ExitStack() as stack:
        conns = {q: stack.enter_context(closing(open_db(src / "mini-db" / (q + ".sqlite"))))
                 for q in sorted({q["db_id"] for q in questions})}
        stem = "judge" if args.judges_only else "transfer"
        stem += "-scored" if args.score else "-inputs"
        target = work / (stem + ("-gold" if args.gold else "") + ".jsonl")
        out = stack.enter_context(target.open("x", encoding="utf-8"))
        for q in questions:
            idx = q["question_id"]
            row = frozen[idx]
            assert row["db"] == q["db_id"]
            db = conns[q["db_id"]]
            texts = draws[str(idx)]
            assert len(texts) == 5
            cache, scores, slots = {}, {}, []
            for j, sql in enumerate(texts):
                old = row["slots"][j]
                assert sha(sql.encode()) == old["sha"]
                prior = struct.unpack("<f", struct.pack("<f", log(texts.count(sql) / 5)))[0]
                assert prior == old["prior"]
                clock = (idx, j) == (194, 4)
                if sql not in cache:
                    status, cols, rows = query(db, sql, 30)
                    if clock:
                        assert status == "ok"
                        cols, display = reconstruct_clock(db, sql)
                    else:
                        display = rows[:5] if status == "ok" else None
                    shown = pd.DataFrame(display, columns=cols).to_string(index=False)[:5000] if status == "ok" else "ERROR"
                    prompt = f"-- question: {q['question']}\n-- SQL:\n{sql.lower()}\n-- exec result:\n/*\n{shown}\n*/".replace("\n", "|")
                    ids = token.encode(prompt, truncation=True, max_length=512)
                    key = sha(struct.pack(f"<{len(ids)}I", *ids))
                    cache[sql] = (status, rows, cols, key, ids)
                status, rows, cols, key, ids = cache[sql]
                if key != row["tokens"][j]:
                    raise ValueError(f"Changed input digest on question {idx}, slot {j}. Check versions, row order and timeouts.")
                counts["token_positions"] += 1
                record = dict(sql_sha256=old["sha"], token=ids, prior=prior, status=status)
                if status != old["status"]:
                    counts["different_status"] += 1
                if not clock and status == "ok" and sha(repr((len(cols), rows)).encode()) != old["ord"]:
                    counts["changed_ordered_rows"] += 1
                if args.score:
                    if key not in scores:
                        scores[key] = score(ids)
                    record["logyes"] = scores[key]
                    worst = max(worst, abs(scores[key] - old["logyes"]))
                    counts["changed_scores"] += int(scores[key] != old["logyes"])
                slots.append(record)
            if args.gold:
                # The fresh query answers are derived after reconstruction of all five inputs.
                gs, _, gold_rows = query(db, q["SQL"], 30)
                if gs == "cap":
                    gs, _, gold_rows = query(db, q["SQL"], 120)
                gold = set(gold_rows) if gs == "ok" else None
                counts["changed_gold_status"] += int(gs != row["gold_status"])
                for record, sql, old in zip(slots, texts, row["slots"], strict=True):
                    status, rows = cache[sql][:2]
                    record["ex"] = None if gold is None else int(status == "ok" and set(rows) == gold)
                    counts["changed_ex"] += int(record["ex"] != old["ex"])
                if str(idx) in judges:
                    distinct = list(dict.fromkeys(texts))
                    bits = [slots[texts.index(t)]["ex"] for t in distinct]
                    counts["judge_questions"] += 1
                    counts["changed_judge_ex_vectors"] += int(bits != judges[str(idx)]["ex"])
            print(packed(dict(id=idx, db=q["db_id"], slots=slots)).decode(), file=out)
    assert counts["token_positions"] == (660 if args.judges_only else 2500)
    if args.gold:
        assert counts["judge_questions"] == 132
    print(json.dumps(dict(counts=counts, max_logp_difference=worst if args.score else None), sort_keys=True))


if __name__ == "__main__":
    main()
