"""Check the two post hoc preview examples against the original LEVER release."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from project_inputs import serial, sha


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE / "short-previews.json"
MEMBER = "spider/spider_codex_verification_dev.jsonl"


def project(archive):
    manifest = json.loads((HERE.parent / "lever-5080/source/historical/lever-manifest.json").read_bytes())
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["files"]["lever.zip"]:
            raise ValueError("Unexpected LEVER archive digest")
    with ZipFile(archive) as released:
        member = released.read(MEMBER)
    if sha(member) != manifest["member"]:
        raise ValueError(f"Unexpected digest for {MEMBER}")
    with ZipFile(HERE / "records.zip") as recorded:
        positions = {row["id"]: row for row in json.loads(recorded.read("input-coordinates.json"))}

    lines = member.splitlines()
    projection = {}
    for qid in (114, 160):
        original = json.loads(lines[qid])
        coords = positions[qid]
        assert sha(original["metadata"]["question"].encode()) == coords["question"]
        headings = set()
        successful = integer_zero = errors = 0
        for program, slot in zip(original["generated_programs"], coords["slots"], strict=True):
            assert sha(program["code"].encode()) == slot["literal"]
            preview = program["exec_result"]
            if isinstance(preview, str):
                assert slot["view"] is None
                errors += 1
                continue
            assert sha(serial(preview)) == slot["view"] and len(preview["data"]) == slot["view_rows"]
            headings.add(tuple(preview["columns"]))
            successful += 1
            cells = preview["data"]
            if cells == [[0]] and type(cells[0][0]) is int and len(preview["columns"]) == 1:
                integer_zero += 1
        projection[str(qid)] = dict(slots=len(coords["slots"]), successful=successful, errors=errors,
                                    one_row_one_integer_zero=integer_zero, heading_lists=len(headings))
    return projection


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="publisher's lever_verification_data.zip")
    projection = project(parser.parse_args().archive)
    if projection != json.loads(EXAMPLES.read_bytes()):
        raise ValueError("Publisher previews differ from short-previews.json")
    print(json.dumps(projection, indent=2, sort_keys=True))
