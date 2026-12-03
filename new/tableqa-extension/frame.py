"""Share only question/table fingerprints and source ordinals needed to verify exposure and the roster."""
import gzip,json
from pathlib import Path
import sys
from intake import data,enc,qkey,sha

def main(root):
    qs=data(root/"sources/qa")
    tables={r["id"]:sha(enc([r["header"],r["types"],r["rows"]])) for r in data(root/"sources/tables")}
    frame=[{"id":i,"db":q["table_id"],"cluster":tables[q["table_id"]],"text_hash":qkey(q["question"])} for i,q in enumerate(qs)]
    out=("\n".join(enc(v) for v in frame)+"\n").encode()
    (root/"source-index.jsonl.gz").write_bytes(gzip.compress(out,mtime=0))
if __name__=="__main__":main(Path(sys.argv[1]))
