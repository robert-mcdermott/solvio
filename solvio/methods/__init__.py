"""Solvio's tested methods for generated programs, sent along with every program that uses them.

A program names the version it was written for in its import. A released version never changes, so an
old program or a saved lab method keeps giving the same result. This package only handles the files as
text. Their packages are installed in the analysis image and not on the server.
"""

import re
from pathlib import Path

FOLDER = Path(__file__).parent
CURRENT = 3
IMPORT = re.compile(r"^[ \t]*(?:from|import)[ \t]+solvio_v(\d{1,3})\b", re.M)
NAMES = {
    "pca": "principal components",
    "embed": "UMAP or t-SNE map",
    "clusters": "cluster finding",
    "differential": "comparison of many features",
    "counts": "comparison of sequencing counts",
    "enriched": "enriched gene sets",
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
from solvio_v3 import Study
s = Study()
d = s.read("data.csv")                        # a DataFrame. Use this and not pandas, to count rows
d = s.exclude(d, d["arm"].isna(), "no arm")   # records the rows left out
x = s.numeric(d, skip=["id", "age"])          # or list the feature columns yourself
s.pca(d, x, by=["arm", "batch"])              # map, and variance linked to each column
s.embed(d, x, by=["type"], method="umap")     # or "tsne". Measures separation in the data
s.clusters(d, x, by=["type"])                 # their number, which may be 1, and what marks each
s.differential(d, x, "arm", high="treated", low="control", adjust=["batch"], fdr=0.05)
s.counts(d, x, "arm", high="treated", low="control", adjust=["batch"], fdr=0.05)  # raw counts only
s.enriched(genes, background=tested, name="Genes higher in treated", shuffle=["arm"])  # human GO processes
s.heatmap(d, x, by=["arm"], most=40)          # the features that vary most
s.covers("phrase from the question", "how it was handled")   # one for each part of the question
s.save()                                      # writes a complete out/result.json. Never edit it

- Keep the file's own column names. The names arm, batch and type above are examples.
- Keep IDs, ages, group codes and other annotations out of the features.
- To report more components, each with its link to every column in by: s.pca(..., components=10).
- Each method returns its tables for further work, such as s.pca(...)["scores"] or ["components"]. Never
  repeat a method with your own code. Two versions that scale the data differently confuse the reader.
- One row per gene: first d = s.turn(table, "gene"), then d = s.join(d, sheet, on="sample", other="sample_id").
- Raw sequencing counts, such as RNA-seq: compare groups with counts, on the raw values. It runs edgeR,
  or method="deseq2" or "voom" if the question names one. The other methods expect a log scale, so give
  them logged = s.log_cpm(d, x). Never use differential on logged counts.
- If you call differential or counts twice, such as with and without an adjustment, the names repeat.
  Set n = len(s.estimates) before the second call. After it, say in each name what is different:
  for e in s.estimates[n:]: e["name"] += ", not adjusted for batch"
- TPM, FPKM, intensities and concentrations: take a logarithm first, then use differential. Leave out
  the logarithm if the values are on a log scale already, which means between about 0 and 40. If you do
  more than that, such as centering each sample, say so with scale="log2, median-centered".
- clusters already reports how many rows each cluster has, the features that are high or low in it, a
  heatmap and a table of every feature. That answers which features mark each one. Never compare
  clusters with each other on the features that made them, with your own code or with differential.
- To color a map by cluster: d["cluster"] = s.clusters(d, x)["labels"], then s.embed(d, x, by=["cluster"]).
  Give the column a name that the file doesn't have.
- If the question sets the number of clusters: s.clusters(d, x, k=4). It still says how many the data support.
- counts and differential already report the group sizes, how many genes differ, higher and lower, the ten
  strongest with intervals, a table of every gene and a volcano plot. Do not report any of these again.
- counts returns gene, log2_fold_change, p and adjusted_p for every tested gene, and differential returns
  feature, difference, p and adjusted_p. For enriched, choose genes from that table and give its whole
  gene column as the background. sets="MF" or "CC" tests other parts of the Gene Ontology, and a
  DataFrame with columns for the set and the gene tests your own sets, such as from an attached file.
- Your own additions: s.estimate(name, value, low=, high=, p=, null=, statistic=("t", 2.1), unit=,
  shuffle=["outcome"], how="definition"), s.group(label, {"arm": "treated"}, n),
  s.figure(fig, "plot.png", caption), s.csv(table, "t.csv", caption), s.note(limit), s.describe(method).
  shuffle takes only columns of the files, never one that your program made.
- Call only what the question needs. pca already colors its figure by the columns in by. A message that
  starts with "Problem" says what to change."""


def version(program):
    """The version a program was written for, or None."""
    found = IMPORT.search(program)
    return int(found[1]) if found and (FOLDER / f"v{int(found[1])}.py").is_file() else None


def attached(program):
    """The files that this program needs beside its inputs. A version builds on the ones before it."""
    return {
        f"solvio_v{v}.py": (FOLDER / f"v{v}.py").read_bytes()
        for v in range(1, (version(program) or 0) + 1)
    }


def used(program, output=""):
    """The tested methods a program calls, in order. Read from its text and not from its result.

    From version 2 the output says which of them ran, because a program can hold a branch for other data.
    """
    if not version(program):
        return []
    calls = re.findall(rf"\.({'|'.join(NAMES)})\(", program)
    if ran := re.findall(r"^Tested methods that ran: (.*)$", output, re.M):
        calls = [c for c in calls if c in ran[-1].split(", ")]
    return [NAMES[c] for c in dict.fromkeys(calls)]
