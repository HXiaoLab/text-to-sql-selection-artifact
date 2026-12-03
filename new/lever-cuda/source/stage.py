"""Stage the original publisher downloads inside a private remote worker directory."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
YALE="00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"
STATE="702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf"

def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def validate(path, expected):
    if checksum(path)!=expected:
        raise ValueError(f"source checksum failed: {path.name}")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("lever-zip","spider-zip","model-dir","work"):
        parser.add_argument("--"+k, type=Path, required=True)
    args=parser.parse_args()
    manifest=json.loads((HERE/"historical/lever-manifest.json").read_bytes())
    args.work.mkdir(parents=True,exist_ok=True)
    if any(args.work.iterdir()):
        parser.error("choose an empty or new private work directory")
    validate(args.lever_zip,manifest["files"]["lever.zip"])
    validate(args.spider_zip,YALE)
    validate(args.model_dir/"pytorch_model.bin",STATE)
    config_hashes=json.loads((HERE/"model-files.json").read_bytes())
    for name,expected in config_hashes.items():
        validate(args.model_dir/name,expected)
    (args.work/"lever-db").mkdir()
    with ZipFile(args.spider_zip) as z:
        for db,expected in manifest["db_images"].items():
            image=z.read(f"spider_data/database/{db}/{db}.sqlite")
            if hashlib.sha256(image).hexdigest()!=expected:
                raise ValueError(f"database image checksum failed: {db}")
            (args.work/"lever-db"/(db+".sqlite")).write_bytes(image)
    copyfile(args.lever_zip,args.work/"lever.zip")
    target=args.work/"lever-model"
    target.mkdir()
    for name in [*config_hashes,"pytorch_model.bin"]:
        copyfile(args.model_dir/name,target/name)
    print(f"Verified original inputs and staged {len(manifest['db_images'])} database images.")
if __name__=="__main__":
    main()
