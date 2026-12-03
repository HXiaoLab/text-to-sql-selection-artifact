"""Export the training-only score probabilities supplied to the two recorded planners."""
import argparse
import csv
from pathlib import Path

from calibration import local_fitter
from replay import ENDPOINTS, read_inputs, trainer


def export(evidence, destination):
    inputs, _, _ = read_inputs(evidence)
    spider_prior = trainer(inputs)
    bird = [q for q in inputs if q["panel"] == "bird" and q["scores"]]
    bird_prior = local_fitter(bird)
    with destination.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["training_panel", "excluded_database", "endpoint", "source_rank_1based",
                         "shared_cached_label", "P_zero", "P_interior", "P_one"])
        for family in sorted({row["family"] for row in inputs}):
            for rank, prob in enumerate(spider_prior(family), 1):
                writer.writerow(["Spider balanced", family, "all", rank, "pooled", *prob])
        for family in sorted({row["family"] for row in bird}):
            for endpoint in ENDPOINTS:
                for (rank, shared), prob in sorted(bird_prior(family, endpoint).items()):
                    writer.writerow(["BIRD gate", family, endpoint, rank + 1, shared, *prob])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    export(args.evidence, args.destination)
