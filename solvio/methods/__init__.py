"""Solvio's tested methods for generated programs, sent along with every program that uses them.

A program names the version it was written for in its import. A released version never changes, so an
old program or a saved lab method keeps giving the same result. This package only handles the files as
text. Their packages are installed in the analysis image and not on the server.
"""

import re
from pathlib import Path

FOLDER = Path(__file__).parent
CURRENT = 1
IMPORT = re.compile(r"^[ \t]*(?:from|import)[ \t]+solvio_v(\d{1,3})\b", re.M)
NAMES = {
    "pca": "principal components",
    "embed": "UMAP or t-SNE map",
    "clusters": "cluster finding",
    "differential": "comparison of many features",
    "heatmap": "clustered heatmap",
}

GUIDE = """

Tested methods. These Python methods are ready for work with many features or unlabeled groups. Always
use them instead of writing your own PCA, UMAP, t-SNE, clustering, heatmap or gene-by-gene comparison,
including when the question only asks how many clusters or populations there are. Each one handles
blanks, saves its figure and tables, and records its groups, estimates and limits. Write any other
analysis yourself, in the same program if you like. Do not use them for ordinary questions about one
or a few outcomes.

import sys; sys.path.insert(0, "in")
from solvio_v1 import Study
s = Study()
d = s.read("data.csv")                        # a DataFrame. Use this and not pandas, to count rows
d = s.exclude(d, d["arm"].isna(), "no arm")   # records the rows left out
x = s.numeric(d, skip=["id", "age"])          # or list the feature columns yourself
s.pca(d, x, by=["arm", "batch"])              # map, and variance linked to each column
s.embed(d, x, by=["type"], method="umap")     # or "tsne". Measures separation in the data
s.clusters(d, x, by=["type"])                 # finds the number, which may be 1. k=4 sets it
s.differential(d, x, "arm", high="treated", low="control", adjust=["batch"], fdr=0.05)
s.heatmap(d, x, by=["arm"], most=40)          # the features that vary most
s.covers("phrase from the question", "how it was handled")   # one for each part of the question
s.save()                                      # writes out/result.json and prints it

- Keep the file's own column names. The names arm, batch and type above are examples.
- Keep IDs, ages, group codes and other annotations out of the features.
- To report more components, each with its link to every column in by: s.pca(..., components=10).
- Each method returns its tables for further work, such as s.pca(...)["scores"] or ["components"]. Never
  repeat a method with your own code. Two versions that scale the data differently confuse the reader.
- One row per gene: d = s.turn(table, "gene"), then d = s.join(d, sheet, on="sample", other="sample_id").
- Raw sequencing counts: d = s.log_cpm(d, x) first. The other methods expect values on a log scale.
- Your own additions: s.estimate(name, value, low=, high=, p=, null=, statistic=("t", 2.1), unit=,
  shuffle=["outcome"], how="definition"), s.group(label, {"arm": "treated"}, n),
  s.figure(fig, "plot.png", caption), s.csv(table, "t.csv", caption), s.note(limit), s.describe(method).
- Call only what the question needs. pca already colors its figure by the columns in by. A message that
  starts with "Problem" says what to change."""


def version(program):
    """The version a program was written for, or None."""
    found = IMPORT.search(program)
    return int(found[1]) if found and (FOLDER / f"v{int(found[1])}.py").is_file() else None


def attached(program):
    """The file that this program needs beside its inputs."""
    v = version(program)
    return {f"solvio_v{v}.py": (FOLDER / f"v{v}.py").read_bytes()} if v else {}


def used(program):
    """The tested methods a program calls, in order. Read from its text and not from its result."""
    if not version(program):
        return []
    calls = re.findall(rf"\.({'|'.join(NAMES)})\(", program)
    return [NAMES[c] for c in dict.fromkeys(calls)]
