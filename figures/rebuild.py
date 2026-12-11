"""Rebuild six vector figures using the same plotting scripts as the paper."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--data', type=Path, default=HERE/'plot-data.json',
                        help='aggregate JSON, optionally rebuilt by run.py')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error('Choose a new or empty output directory.')
    expected = dict(row.split('  ', 1)[::-1] for row in
                    (HERE/'expected-pdfs.sha256').read_text().splitlines())
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        shutil.copyfile(args.data, tmp/'plot-data.json')
        for script in ['examples.py', 'plots.py']:
            shutil.copyfile(HERE/script, tmp/script)
            subprocess.run([sys.executable, '-B', str(tmp/script)], cwd=tmp, check=True)
        if set(expected) != {p.name for p in tmp.glob('*.pdf')}:
            raise ValueError('Unexpected figure inventory')
        for name, digest in expected.items():
            shutil.copyfile(tmp/name, out/name)
            same = hashlib.sha256((out/name).read_bytes()).hexdigest() == digest
            print(name, 'matches reference PDF' if same else 'different bytes, check fonts and renderer')


if __name__ == '__main__':
    main()
