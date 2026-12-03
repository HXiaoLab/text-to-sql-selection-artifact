"""Obtain the five immutable original TableQA source files for remote reconstruction."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import urlopen

ORIGINS={
    "qa":"ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.json",
    "tables":"ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.tables.json",
    "db":"ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.db",
    "ted":"Ted469/Games_NL2SQL/5c5c26af995f1f09aa00bd8d339eb4031b91a0ea/baseline/pred.json",
    "yang":"yangj96/nl2sql/2cb0a38f56bee44d207072136a9f1c31419ece83/submission.json",
}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("root",type=Path);a=parser.parse_args()
    d=a.root/"sources";d.mkdir(parents=True,exist_ok=True)
    local=Path(__file__).resolve().parent
    for name in ("expected-source-hashes.json","expected-generation-hashes.json"):
        shutil.copyfile(local/name,d/name)
    expected=json.loads((d/"expected-source-hashes.json").read_bytes())
    for key,path in ORIGINS.items():
        dst=d/key
        if not dst.exists():
            with urlopen("https://raw.githubusercontent.com/"+path,timeout=180) as r:raw=r.read()
            assert hashlib.sha256(raw).hexdigest()==expected[key]
            dst.write_bytes(raw)
        assert hashlib.sha256(dst.read_bytes()).hexdigest()==expected[key]
if __name__=="__main__":main()
