"""Restrict the unmodified packaged CUDA runner to the 20 preregistered original questions."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
artifact = root / "reviewer/new/lever-cuda"
sys.path.insert(0, str(artifact / "source"))
import measure

measure.ROOT = root / "private-inputs"
measure.RESULT = root / "fresh-20"
measure.RESULT.mkdir()
original_prepare = measure.prepare
selected = json.loads((root / "subset.json").read_bytes())
panel79 = json.loads((artifact / "recorded/panel.json").read_bytes())
assert len(panel79) == 79 and len(selected) == 20


def prepare_subset():
    all_items, historical, anon, rows, tokens, conns = original_prepare()
    restored = json.loads((measure.RESULT / "panel.json").read_bytes())
    assert restored == panel79
    ranked = {}
    for row in restored:
        ranked.setdefault(row["db"], row)
    assert sorted(ranked.values(), key=lambda q: q["hash"]) == selected
    good = {q["id"] for q in selected}
    filtered = [entry for entry in all_items if entry[1] in good]
    assert [i for _, i in filtered] == [row["id"] for row in selected]
    measure.save("panel.json", selected)
    return filtered, historical, anon, rows, tokens, conns


measure.prepare = prepare_subset
measure.main()
