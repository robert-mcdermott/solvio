"""Write a small, fictional single-cell dataset for the local coverage tutorial."""

import argparse
from pathlib import Path

import anndata as ad
import h5py
import numpy as np
import pandas as pd
from scipy import sparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--longitudinal", action="store_true", help="Add fictional within-donor changes"
    )
    args = parser.parse_args()
    path = args.output
    if path.exists() or path.suffix.lower() != ".h5ad":
        parser.error("Choose a new .h5ad path.")
    rows = []
    # Multiple observations per specimen. Each cohort has different follow-up coverage.
    for arm, counts in (("Cohort A", (12, 10, 8)), ("Cohort B", (10, 7, 0))):
        for week, donors in zip((0, 4, 8), counts, strict=True):
            for number in range(1, donors + 1):
                donor = f"{arm[-1]}{number:02d}"
                sample = f"{donor}-W{week}"
                rows.extend([(donor, sample, arm, week)] * (10 + number))
    rows.extend([(None, None, "Cohort A", 4), ("B01", "B01-U", "Cohort B", None)])
    obs = pd.DataFrame(
        rows,
        columns=["donor_id", "sample_id", "condition", "visit"],
        index=[f"cell-{i}" for i in range(len(rows))],
    )
    obs["visit"] = obs["visit"].astype("Int32")
    # Fictional intensities. Unequal cell counts and one donor with no usable values.
    obs["fluorescence"] = [
        np.nan
        if donor == "A02" and week == 4
        else 100 + 4 * int(donor[1:]) + i % 5
        if donor
        else 100
        for i, (donor, _, _, week) in enumerate(rows)
    ]
    if args.longitudinal:
        # Vary changes across donors and cohorts independently of the number of cells.
        obs["fluorescence"] += [
            (week / 4) * ((6 if arm == "Cohort A" else -3) + int(donor[1:]) % 5 - 2)
            if donor and week
            else 0
            for donor, _, arm, week in rows
        ]
    matrix = sparse.csr_matrix(np.zeros((len(rows), 3), dtype=np.int32))
    ad.AnnData(X=matrix, obs=obs).write_h5ad(path)
    with h5py.File(path, "r+") as root:
        root["obs/fluorescence"].attrs["unit"] = "AU"
        root["obs/visit"].attrs["unit"] = "week"


if __name__ == "__main__":
    main()
