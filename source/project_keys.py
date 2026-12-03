"""Run at a data holder. Output integer equivalence classes only."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "policies"))
from group_cache_key import cache_key
from vote_cache_key import lex


def classes(values):
    seen = {}
    return [seen.setdefault(key, len(seen)) for key in values]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qwen", type=Path, help="DPC normalized Spider pool JSONL (qid, candidates)")
    parser.add_argument("generated", type=Path, help="sealed TableQA-8 JSONL (id, sql)")
    parser.add_argument("panel", type=Path, help="numeric seal listing pool IDs, literal hashes and volatility")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    panel = json.loads(args.panel.read_text())
    result = {}
    for name, path, field, id_field in [("qwen", args.qwen, "candidates", "qid"),
                                       ("TableQA-8", args.generated, "sql", "id")]:
        requested = {str(q["id"]): q for q in panel[name]}
        projected = {}
        with path.open(encoding="utf8") as source:
            for line in source:
                item = json.loads(line)
                key = str(item[id_field])
                if key not in requested:
                    continue
                assert key not in projected
                sql = item[field]
                seal = requested[key]
                assert [hashlib.sha256(s.encode()).hexdigest() for s in sql] == seal["hashes"]
                if name == "qwen":
                    keys = [cache_key(s) for s in sql]
                else:
                    keys = []
                    for s in sql:
                        seq = None if seal["dynamic"] else lex(s)
                        keys.append(("literal", s) if seq is None else ("lexical", seq))
                projected[key] = classes(keys)
        assert set(requested) == set(projected)
        result[name] = [projected[str(q["id"])] for q in panel[name]]
    args.output.write_text(json.dumps(result, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
