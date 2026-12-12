"""Render the seven published figures in an empty directory and compare PDF hashes."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from check_data import read, same

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--data', type=Path, default=HERE/'plot-data.json',
                        help='plot-data.json with full-14b.json beside it')
    parser.add_argument('--strict', action='store_true', help='require identical PDF bytes')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error('Choose a new or empty output directory.')
    expected = dict(row.split('  ', 1)[::-1] for row in
                    (HERE/'expected-pdfs.sha256').read_text().splitlines())
    sources = {'plot-data.json': args.data, 'full-14b.json': args.data.with_name('full-14b.json')}
    for name, path in sources.items():
        same(read(path), read(HERE/name), name)
    different = []
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        for name, path in sources.items():
            shutil.copyfile(path, tmp/name)
        for script in ['examples.py', 'plots.py']:
            shutil.copyfile(HERE/script, tmp/script)
            subprocess.run([sys.executable, '-B', str(tmp/script)], cwd=tmp, check=True)
        if set(expected) != {p.name for p in tmp.glob('*.pdf')}:
            raise ValueError('Unexpected figure inventory')
        for name, digest in expected.items():
            shutil.copyfile(tmp/name, out/name)
            if hashlib.sha256((out/name).read_bytes()).hexdigest() != digest:
                different.append(name)
                print(name, 'different bytes, check fonts and renderer')
            else:
                print(name, 'matches reference PDF')
    if args.strict and different:
        raise SystemExit('PDF mismatch: ' + ', '.join(different))


if __name__ == '__main__':
    main()
