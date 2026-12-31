"""Whether a program compared donors or their cells.

The cells of one person or animal are alike. A test that counts them as independent finds far too many
effects, because thousands of cells from three patients are still three patients.
"""

import math
import re

from .code_data import uses

NAME = "Donors are compared, not cells"
# Labels that differ inside each donor. Comparing them cell by cell is usual.
KINDS = re.compile(
    r"(?i)(cell|sub)?.?(type|state|class)|clusters?|annotat|leiden|louvain|lineage|compartment|phase"
)
CONFIRMED = "Each group counts donors, and Solvio counted them again in the file."
MIXED = (
    "Solvio counted the donors again in the file. Some groups count cells: {}. An estimate based on them "
    "looks more certain than it is."
)
# Added to the task of the second program. A test of each gene on its own has little power with a few
# donors, so it would seem to contradict the first.
SECOND = """
The files hold single cells, so sum the raw counts of the cells of each donor in Python. To compare
genes, save these sums and the groups as CSV files, and let the program write and run an R script with
subprocess.run(["Rscript", "--vanilla", ...], check=True) that tests them with edgeR, DESeq2 or
limma-voom. Never fit a model for each gene in Python. In this edgeR, df.total is part of what
glmQLFTest returns, not of what glmQLFit returns. If ages are text, such as “45-year-old stage”, adjust
for the number and not for the text."""


# For the model that plans several steps.
PLANNING = """A file with “single_cell” has one row for each cell. The cells of one donor are alike, so a
comparison of groups needs one value for each donor. The programs have tested methods for that. Name them
in the question and no model of your own: (1) the share of each cell type in every donor, compared between
two groups; (2) the raw counts of each gene added up for each donor in a cell type, compared with edgeR;
(3) the average expression of a few named genes in each donor. The first two can adjust for columns that
describe donors, such as age and sex. Never ask for a model of single cells or of numbers of cells, such
as a binomial or mixed model, for a comparison of groups. If ages are labels, such as “45-year-old
stage”, ask for the age as a number. “labels” lists the cell types, so you can name
them. Use the stored cell types and maps, and don't plan new clusters unless the goal asks for them."""
# Tests of many genes borrow strength from other genes, so they can be surer than their donors alone.
BORROWS = re.compile(r"(?i)edger|deseq|voom|limma|moderated|quasi-likelihood")


def least_p(donors):
    """The logarithm of the p-value for t = 100. No real comparison of this many donors gets there."""
    v = min(max(donors - 2, 2), 300)
    density = math.lgamma((v + 1) / 2) - math.lgamma(v / 2) - math.log(v * math.pi) / 2
    return density + math.log(2 / v) + (v + 1) / 2 * math.log(v) - v * math.log(100)


def too_sure(result, files):
    """An estimate that is far more certain than its number of donors allows, and that number."""
    if not result or not any(g.each for g in result.groups):
        return None
    for file in files:
        about = file.get("cells")
        if not about or not about["patients"]:
            continue
        for e in result.estimates:
            if BORROWS.search(f"{e.name} {e.how or ''}"):
                continue
            narrow = None not in (e.null, e.low, e.high) and e.high > e.low
            narrow = narrow and abs(e.value - e.null) > 50 * (e.high - e.low) / 2
            if narrow or e.p and math.log(e.p) < least_p(about["patients"]):
                return e, about["patients"]
    return None


def second(result, files):
    """What the second program needs to know about the cells. It includes no result."""
    alike = {c for f in files if (a := f.get("cells")) for c in (a["patient"], *a["of_patient"])}
    fewest = {}
    for g in result.groups:
        if g.each and g.least > 1:
            kind = ", ".join(f"{c} “{v}”" for c, v in g.where.items() if c not in alike)
            fewest[kind or "all cells"] = g.least
    if not fewest:
        return SECOND
    cells = "; ".join(f"{kind}: {n}" for kind, n in fewest.items())
    return (
        f"{SECOND} Leave out donors with fewer cells than this in a comparison of genes: {cells}."
    )


def tested(result):
    return any(e.p is not None or None not in (e.low, e.high) for e in result.estimates)


def compared(program, result, files):
    """The single-cell file whose cells were compared as if each were a donor, or None."""
    if not result or result.status != "answered" or not tested(result):
        return None
    for file in files:
        about = file.get("cells")
        if not about:
            continue
        mine = [g for g in result.groups if g.file.rsplit("/", 1)[-1] in ("", file["name"])]
        if any(g.each for g in mine):
            continue
        who, people = about["patient"], set(about["of_patient"])
        between = {c for g in mine for c in g.where}
        if between & people or who and any(not KINDS.search(c) for c in between - {who}):
            return file
        if not between and any(uses(program, c) for c in people) and not uses(program, who):
            return file
        if not who and any(not KINDS.search(c) for c in between):
            return file
    return None


def advice(program, result, files):
    """Ask once for a comparison of donors."""
    file = compared(program, result, files)
    if not file and (found := too_sure(result, files)):
        e, donors = found
        return [
            f"“{e.name[:100]}” is far more certain than {donors} donors allow, so the program seems to "
            "count cells as independent, for example in a model of numbers of cells. Work out one value "
            "for each donor, such as the share of the cell type in percent, and compare these values."
        ]
    if not file:
        return []
    if who := file["cells"]["patient"]:
        return [
            f"The groups of {file['name']} count cells, so the p-values and intervals treat the cells "
            f"of one {who} as independent. Use one value for each {who}, such as the sum of its raw "
            f"counts or its share of cells, and give the groups with “each”: “{who}”. If the "
            "comparison is within each donor, or no estimate depends on it, answer."
        ]
    return [
        f"No column of {file['name']} seems to name the donor of a cell. If one does, "
        "compare one value for each donor. If none does, say in the answer that cells were compared "
        "as if they were independent, which makes the result look more certain than it is."
    ]


def check(program, result, files):
    """What the reader should know about the unit of a comparison."""
    if file := compared(program, result, files):
        who = file["cells"]["patient"]
        count = file["cells"]["patients"]
        some = f"They come from {count} values of {who}. " if who else "The file names no donors. "
        warning = (
            f"This result compares cells of {file['name']} as if they were independent. {some}Cells of "
            "one donor are alike, so the p-values and intervals look more certain than they are."
        )
        return dict(name=NAME, problems=[], warning=warning)
    if found := too_sure(result, files):
        e, donors = found
        warning = (
            f"“{e.name[:100]}” is far more certain than {donors} donors allow. The program probably "
            "counted cells as if they were independent, so don’t rely on its p-values and intervals."
        )
        return dict(name=NAME, problems=[], warning=warning)
    about = [f["cells"] for f in files if f.get("cells")]
    if result and about and any(g.each for g in result.groups):
        # A question can ask for both. Cells of different types can be compared one by one.
        alike = {c for a in about for c in (a["patient"], *a["of_patient"])}
        cells = [g.label for g in result.groups if not g.each and alike & set(g.where)]
        names = ", ".join(cells[:4]) + (f" and {len(cells) - 4} more" if len(cells) > 4 else "")
        return dict(name=NAME, problems=[], note=MIXED.format(names) if cells else CONFIRMED)
    return None
