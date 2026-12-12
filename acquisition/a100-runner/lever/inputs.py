"""Stage just the enrolled images and fields from the bundled public input projection."""
from contextlib import contextmanager, ExitStack, closing
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from native_helpers import connection, digest, packed
from policy import SQLText
from scorer import DATA, checksum

PANEL_SHA = "85cff56db269e98727e9dee4b08963c07125a52833f29a78ffeed4c042f5d06d"


def open_image(path):
    conn = connection(path)
    conn.text_factory = SQLText
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    def authorize(action, arg1, arg2, database, trigger):
        deny_function = action == sqlite3.SQLITE_FUNCTION and str(arg2).lower() in {"load_extension","readfile","writefile"}
        return sqlite3.SQLITE_OK if action in allowed and not deny_function else sqlite3.SQLITE_DENY
    conn.set_authorizer(authorize)
    return conn


@contextmanager
def panel(stage, profile, scratch):
    archive = DATA / "spider-panel.zip"
    if checksum(archive) != PANEL_SHA:
        import hashlib
        with ZipFile(archive) as z:
            pins = json.loads((DATA / "members.json").read_text())
            assert sorted(z.namelist()) == sorted(pins)
            for name, pin in pins.items():
                assert hashlib.sha256(z.read(name)).hexdigest() == pin
    metadata = json.loads((DATA / "manifest.json").read_text())
    images = metadata["db_images"]
    roster = json.loads((DATA / "panel.json").read_text())
    with ExitStack() as stack:
        temp = Path(stack.enter_context(TemporaryDirectory(dir=scratch)))
        zipped = stack.enter_context(ZipFile(archive))
        source = {q["id"]:q for q in json.loads(zipped.read("input.json"))}
        signatures = json.loads(zipped.read("token-fingerprints.json"))
        if len(source) != 100 or sum(len(q["programs"]) for q in source.values()) != 1870:
            raise ValueError("Incomplete Spider source panel")
        ids = [r["id"] for r in roster] if stage=="prepaid" else sorted(source)
        images_archives={name:zipped for name in zipped.namelist() if name.startswith("db/")}
        if profile=="smoke":
            ids = ids[:2]
        questions = [source[i] for i in ids]
        conns = {}
        for db in sorted({q["db"] for q in questions}):
            target = temp/(db+".sqlite")
            with images_archives["db/"+target.name].open("db/"+target.name) as inp, target.open("xb") as out:
                shutil.copyfileobj(inp, out)
            if checksum(target) != images[db]:
                raise ValueError(f"Spider image mismatch {db}")
            conns[db] = stack.enter_context(closing(open_image(target)))
        yield questions, conns, images, signatures


def verify_tokens(q, tokens, signatures):
    actual = [digest(packed(ids)) for ids in tokens]
    if actual != signatures[str(q["id"])]:
        raise ValueError(f"Original 512-token vectors differ on archived question {q['id']}")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False)+"\n")


def emit(handle, row):
    handle.write(json.dumps(row, separators=(",",":"), allow_nan=False)+"\n")
    handle.flush()
