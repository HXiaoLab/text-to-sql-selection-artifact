"""Split the pinned single safetensors file into byte-identical tensor payloads for Windows."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys


def shard(root):
    base = root / "base"
    src = base / "model.safetensors"
    if hashlib.file_digest(src.open("rb"), "sha256").hexdigest() != "dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01":
        raise ValueError("Unrecognized base weights")
    dest = root / "base_sharded"
    dest.mkdir(exist_ok=True)
    for path in base.iterdir():
        if path.suffix in (".json", ".txt"):
            shutil.copyfile(path, dest / path.name)
    with src.open("rb") as inp:
        n = struct.unpack("<Q", inp.read(8))[0]
        layout = json.loads(inp.read(n))
        metadata = layout.pop("__metadata__", {})
        offset = 8 + n
        groups, group, size = [], [], 0
        for name, spec in sorted(layout.items(), key=lambda kv: kv[1]["data_offsets"][0]):
            beg, end = spec["data_offsets"]
            if group and size + end - beg > 1_200_000_000:
                groups.append(group)
                group, size = [], 0
            group.append(name)
            size += end - beg
        groups.append(group)
        index = {}
        total = 0
        for i, names in enumerate(groups, 1):
            name = f"model-{i:05d}-of-{len(groups):05d}.safetensors"
            header = {"__metadata__": metadata}
            pos = 0
            for key in names:
                spec = layout[key]
                beg, end = spec["data_offsets"]
                header[key] = {**spec, "data_offsets": [pos, pos + end - beg]}
                pos += end - beg
                index[key] = name
            packed = json.dumps(header, separators=(",", ":")).encode()
            packed += b" " * (-len(packed) % 8)
            total += pos
            digest = hashlib.sha256()
            shard_path = dest / name
            with shard_path.open("wb") as out:
                out.write(struct.pack("<Q", len(packed)))
                out.write(packed)
                for key in names:
                    beg, end = layout[key]["data_offsets"]
                    inp.seek(offset + beg)
                    remaining = end - beg
                    while remaining:
                        block = inp.read(min(8 << 20, remaining))
                        if not block:
                            raise EOFError(key)
                        digest.update(block)
                        out.write(block)
                        remaining -= len(block)
            with shard_path.open("rb") as check:
                check.seek(8 + len(packed))
                if hashlib.file_digest(check, "sha256").digest() != digest.digest():
                    raise ValueError("Repacked tensor mismatch")
            print(i, name, pos, flush=True)
        (dest / "model.safetensors.index.json").write_text(json.dumps({"metadata": {"total_size": total}, "weight_map": index}), encoding="utf-8")


if __name__ == "__main__":
    shard(Path(sys.argv[1]))
