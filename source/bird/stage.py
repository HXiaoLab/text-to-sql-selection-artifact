"""Prepare private source files in the current directory for a fresh SQLite acquisition."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import urlopen
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zip_source import archive

HERE=Path(__file__).resolve().parent
PUBLISHER="https://raw.githubusercontent.com/RUCKBReasoning/OmniSQL/a66d732010c89fac4353488d1c59e0b06f92b742/train_and_evaluate/"


def check(path,expected):
    with path.open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest()==expected, path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prior-artifact",required=True,type=Path,help="Parent source/bird/inputs directory")
    p.add_argument("--legacy",required=True,type=Path,help="Directory with uncompressed cache.jsonl and arrivals.jsonl")
    p.add_argument("--images",type=Path,help="Optional mirror of original sqlite images")
    args=p.parse_args()
    parent=args.prior_artifact
    shutil.copy(parent/"sources.json","sources.json")
    pins=json.loads(Path("sources.json").read_bytes())
    for src,name,sha in [
        (parent/"roster.jsonl","roster.jsonl","02b42c925f8e907e136e5bb3e116b893e5a817e7ed2d2f4f70c39f954bfbdf98"),
        (parent/"evidence"/"capture.json.gz","capture.json.gz","2a78317c93482945fffedaffe9f130358bb7bc19f10780d7b8397478623afc0e"),
        (args.legacy/"cache.jsonl","cache.jsonl","f6e4e134d1624cfa1490049f70a40d09a86e9e5ca0668a1fdbfdb3fec752981f"),
        (args.legacy/"arrivals.jsonl","arrivals.jsonl","aed2829729a7faf8b707bd53d21fda570ff4395e31e6cb39cbf6b8a7302236a1")]:
        check(src,sha)
        shutil.copy(src,name)
    for name,sha in [
        ("evaluate_bird.py","5ae11cdb48afe7ce1920c51fa549f5a5b0fe0c643248a189c56bd4e855ec771a"),
        ("evaluate_spider.py","a31432e9ed3d09a3dd5f57ed959cc6c09f4766522da6c98a4e52b5e4d12133b7")]:
        with urlopen(PUBLISHER+name,timeout=30) as response:
            Path(name).write_bytes(response.read())
        check(Path(name),sha)
    pred_root="OmniSQL_eval_results/OmniSQL-7B_dev_bird/"
    with archive("pred",Path(".")) as z:
        for name,member,sha in [
            ("preds.json","sampling_.json",pins["files"]["preds.json"]),
            ("publisher.json","sampling__pred_major_voting_sqls.json","289cf9c9abba5cd68f4515813eef6c392013d53c136aab2d134ecb2a163155ae")]:
            Path(name).write_bytes(z.read(pred_root+member))
            check(Path(name),sha)
    Path("db").mkdir(exist_ok=True)
    for db,item in pins["images"].items():
        dest=Path("db",db+".sqlite")
        if args.images and (args.images/dest.name).is_file():
            src=args.images/dest.name
            if src.stat().st_size==item["bytes"]:
                with src.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()==item["sha256"]:
                        shutil.copy(src,dest)
        if not dest.exists():
            with archive("data",Path(".")) as z:
                dest.write_bytes(z.read(item["member"]))
        check(dest,item["sha256"])
    print("Verified inputs for all eleven original database images.")

if __name__=="__main__":
    main()
