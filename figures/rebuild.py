"""Render the current five main figures and three appendix figures."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    for script, drawing in [
        ('manuscript_figures.py', None),
        ('delivery_overview.py', 'delivery-overview.drawio'),
        ('reviewer_figures.py', None),
        ('selection_workflow.py', 'selection-workflow.drawio'),
    ]:
        command = [sys.executable, str(HERE / script), '--output', str(output)]
        if drawing:
            command.extend(['--from-drawio', str(HERE / drawing)])
        subprocess.run(command, check=True)


if __name__ == '__main__':
    main()
