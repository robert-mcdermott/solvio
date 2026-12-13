"""Fixed, content-pinned public teaching datasets for the analysis importer."""

import hashlib
import json
from dataclasses import asdict, dataclass

from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class Dataset:
    id: str
    title: str
    url: str
    attribution: str
    reference: str
    license: str
    rows: int
    columns: int
    size: int
    sha256: str
    header: str = ""

    @property
    def version(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


CATALOG = {
    item.id: item
    for item in [
        Dataset(
            "penguins",
            "Palmer penguins",
            "https://raw.githubusercontent.com/allisonhorst/palmerpenguins/main/inst/extdata/penguins.csv",
            "Horst, Hill & Gorman (2020) · Palmer Station LTER",
            "https://allisonhorst.github.io/palmerpenguins/",
            "CC0",
            344,
            8,
            15241,
            "f204db2c753b0937caac3cb35258562c14f073e4bbc76be24b4c51ce22767a93",
        ),
        Dataset(
            "iris",
            "Iris measurements",
            "https://archive.ics.uci.edu/ml/machine-learning-databases/iris/iris.data",
            "Fisher (1936) · UCI Machine Learning Repository",
            "https://doi.org/10.24432/C56C76",
            "CC BY 4.0",
            150,
            5,
            4551,
            "6f608b71a7317216319b4d27b4d9bc84e6abd734eda7872b71a458569e2656c0",
            "sepal_length_cm,sepal_width_cm,petal_length_cm,petal_width_cm,species",
        ),
    ]
}


# Planning metadata is keyed by the pinned upstream bytes. Adding these hints
# does not change the registered download or invalidate existing lab grants.
SCHEMAS = {
    "penguins": "species,island,bill_length_mm,bill_depth_mm,flipper_length_mm,body_mass_g,sex,year",
    "iris": CATALOG["iris"].header,
}
CSV_HASHES = {
    "iris": "b9c2c79bfac42185ece47e3c0ac4b646594eccc0cf279546dd336b626ec9e70c",
}


def fields(item):
    return [
        {
            "id": f"c{i}",
            "label": name,
            "kind": "label" if name in {"species", "island", "sex"} else "number",
        }
        for i, name in enumerate((item.header or SCHEMAS[item.id]).split(","), 1)
    ]


def load_datasets(env):
    mode = env.get("SOLVIO_DATASET_ACCESS", "offline")
    if mode not in ("offline", "restricted", "review"):
        raise ImproperlyConfigured("SOLVIO_DATASET_ACCESS must be offline, restricted or review.")
    names = {s.strip() for s in env.get("SOLVIO_PUBLIC_DATASETS", "").split(",") if s.strip()}
    if names - CATALOG.keys() or (mode != "offline" and not names):
        raise ImproperlyConfigured(
            "Choose registered SOLVIO_PUBLIC_DATASETS when enabling imports."
        )
    return {} if mode == "offline" else {key: mode for key in CATALOG if key in names}
