"""Run one fixed nf-core/differentialabundance release on the built-in example only."""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from deploy.nextflow.runtime import VERSION, artifacts, retrieve

from . import differentialabundance as da

ARCHIVE = (
    f"https://codeload.github.com/nf-core/differentialabundance/tar.gz/{da.REVISION}",
    "cd58bc41e620775e8bfc4b993d83474619985a4af268afd000e89edd836388d1",
    3660190,
)
PLUGIN = (
    "https://github.com/nextflow-io/nf-schema/releases/download/2.5.1/nf-schema-2.5.1.zip",
    "f3833d0c29a51dc5e3759e00a6af87fcb1e989c94d1c1e7995d06e3f7090c461",
    478526,
)
# The generic_matrix branch only. The release uses a dedicated report image.
IMAGES = {
    "VALIDATOR|PLOT_EXPLORATORY|PLOT_DIFFERENTIAL|SHINYNGS_APP": (
        "r-shinyngs",
        "73c082936f3eae7f4b0083eba21d8a53d79ab922edd4d14ab5ed172204ca2a85",
    ),
    "QUARTONOTEBOOK": (
        "differentialabundance-report",
        "796a346f0f7eeb779422957a568d9e39c4943700c90749b71c2232d6c77711c6",
    ),
    "CUSTOM_MATRIXFILTER": (
        "r-base",
        "ae24f6fae2b7676d657e809b2d415d2030516b0a7366bdf99564cbd125eee3e3",
    ),
    "CUSTOM_FILTERDIFFERENTIALTABLE": (
        "pandas_python",
        "83760bb20b6e622e6a44874e20929bd7c441da057564da5a1b093f4c1f2b4402",
    ),
    "MAKE_REPORT_BUNDLE": (
        "p7zip",
        "b6307567044cd39c85d0c565b4ae44bd04c896c6d95503be34629d79ee766470",
    ),
    "CSVTK_JOIN": (
        "csvtk",
        "b13e22e5eceebf0cf6406c88305210e8e64242f93d09d6a71bbc8a5f13645b69",
    ),
    "LIMMA_DIFFERENTIAL": (
        "bioconductor-edger_bioconductor-limma",
        "808b7caaf6113abb485a489a934a57c5ddfbd48353c089a9ace18524ffc84baf",
    ),
}
TASK_IMAGES = {
    task: f"community.wave.seqera.io/library/{repo}@sha256:{digest}"
    for names, (repo, digest) in IMAGES.items()
    for task in names.split("|")
}


def config():
    selectors = "\n".join(
        f"    withName: '{task}' {{ container = '{image}' }}" for task, image in TASK_IMAGES.items()
    )
    # Version 2.0.0 looks up the contrast labels in meta.params, where they are
    # absent. Use the same contrast metadata as the statistical module.
    plot = """
    withName: 'PLOT_DIFFERENTIAL' {
        ext.args = {
            def groups = [forward_study: ['Luminal','Basal'], reverse_study: ['Basal','Luminal']]
            if (groups[meta.id] != [meta.reference, meta.target]) {
                throw new IllegalArgumentException('Unexpected volcano contrast')
            }
            return "--reference_level ${meta.reference} --treatment_level ${meta.target} " +
                   "--feature_id_col feature_id --diff_feature_id_col feature_id " +
                   "--fold_change_col logFC --p_value_column adj.P.Val --unlog_foldchanges " +
                   "--fold_change_threshold 2.0 --p_value_threshold 0.05 --palette_name Set1"
        }
    }"""
    return f"""executor.queueSize = 1
process {{
    resourceLimits = [cpus: 1, memory: 2.GB, time: 15.min]
    stageInMode = 'copy'
    errorStrategy = 'terminate'
{selectors}{plot}
}}
podman.runOptions = '--platform=linux/amd64 --pull=never --network=none --http-proxy=false --cap-drop=ALL --security-opt=no-new-privileges --read-only --tmpfs=/tmp:rw,exec,nosuid,nodev,size=512m,mode=1777 --pids-limit=200 --cpus=1 --memory=2g --memory-swap=2g --env HOME=/tmp --env TZ=UTC --env OPENBLAS_NUM_THREADS=1 --timeout=900'
trace.fields = 'task_id,hash,name,status,exit,duration,container'
"""


WORKFLOW = "source/workflows/differentialabundance.nf"


def align_shiny(folder):
    """Order only the staged app inputs, leaving statistics and report code intact."""
    path = folder / WORKFLOW
    source = path.read_bytes()
    if (
        hashlib.sha256(source).hexdigest()
        != "10acdf29ff1ec019ae9d4c67964e54d10a2d46a2a2117a5ba5ce966969e16579"
    ):
        raise ValueError("Unexpected workflow revision")
    # In 2.0.0 the contrast sheet is sorted but the corresponding list of
    # tables can arrive in either order. Shiny pairs them by position.
    anchor = b"contrasts_and_differential: [meta, contrast_file, differential_results]"
    if source.count(anchor) != 1:
        raise ValueError("Missing Shiny input channel")
    path.write_bytes(
        source.replace(
            anchor,
            b"""contrasts_and_differential:
            [meta, contrast_file, contrast_file.readLines().drop(1).collect { line ->
                def resultName = line.split(',')[0] + '.limma.results.tsv'
                def matches = differential_results.findAll { item -> item.name == resultName }
                if (matches.size() != 1) { error("Missing or duplicate table for " + resultName) }
                matches[0]
            }]""",
        )
    )


def prepare(folder, download):
    archive = retrieve(*ARCHIVE, download=download)
    plugin = retrieve(*PLUGIN, download=download)
    runtime = retrieve(*artifacts("aarch64")["nextflow"], download=download)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        tar.extractall(folder, filter="data")
    source = folder / f"differentialabundance-{da.REVISION}"
    source.rename(folder / "source")
    align_shiny(folder)
    files = {name: (folder / "source" / name).read_bytes() for name in da.PINS}
    inputs, expected = da.reference(files)
    params = da.PARAMS | {"igenomes_ignore": True}
    inputs["params.json"] = json.dumps(params).encode()
    for name, data in inputs.items():
        (folder / name).write_bytes(data)
    with zipfile.ZipFile(io.BytesIO(plugin)) as package:
        package.extractall(folder / "nxf/plugins/nf-schema-2.5.1")
    (folder / "nextflow").write_bytes(runtime)
    (folder / "nextflow").chmod(0o700)
    (folder / "local.config").write_text(config())
    return inputs, expected


def workflow_environment(folder, java, connection):
    env = {k: os.environ[k] for k in ("PATH", "HOME")}
    env.update(
        SOLVIO_CLOUD_ONLY="1",
        JAVA_HOME=str(java.resolve(strict=True)),
        NXF_HOME=str(folder / "nxf"),
        NXF_OFFLINE="true",
        NXF_DISABLE_CHECK_LATEST="true",
        NXF_ANSI_LOG="false",
        NXF_OPTS=f"-Xms64m -Xmx640m -XX:ActiveProcessorCount=2 -Duser.home={folder}/nxf",
    )
    if connection:
        env["CONTAINER_CONNECTION"] = connection
    return env


def workflow_command():
    return [
        "./nextflow",
        "run",
        "source",
        "-profile",
        "generic_matrix,podman",
        "-c",
        "local.config",
        "-offline",
        "-params-file",
        "params.json",
    ]


def run(folder, java, connection, download):
    env = workflow_environment(folder, java, connection)
    info = subprocess.check_output(
        ["podman", "info", "--format", "{{.Host.Security.Rootless}}"], env=env, timeout=30
    )
    if info.strip() != b"true":
        raise ValueError("Use a rootless Podman connection")
    for image in sorted(set(TASK_IMAGES.values())):
        if subprocess.run(["podman", "image", "exists", image], env=env, timeout=30).returncode:
            if not download:
                raise ValueError(f"Missing {image}. Use --download to cache the pinned images.")
            subprocess.run(
                ["podman", "pull", "--platform", "linux/amd64", image],
                check=True,
                env=env,
                timeout=1800,
            )
    subprocess.run(
        workflow_command(),
        cwd=folder,
        env=env,
        check=True,
        timeout=5400,
    )


def check_trace(path):
    # A successful workflow exit alone cannot tell us whether a channel was empty.
    tasks = {}
    with path.open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            task = row["name"].split(" (")[0].split(":")[-1]
            if task not in TASK_IMAGES or row["container"] != TASK_IMAGES[task]:
                raise ValueError(f"Unexpected task or image for {task}")
            if row["exit"] != "0" or row["status"] != "COMPLETED":
                raise ValueError(f"Unsuccessful task {task}")
            tasks[task] = tasks.get(task, 0) + 1
    twice = {
        "LIMMA_DIFFERENTIAL",
        "CSVTK_JOIN",
        "PLOT_DIFFERENTIAL",
        "CUSTOM_FILTERDIFFERENTIALTABLE",
    }
    if tasks != {k: 2 if k in twice else 1 for k in TASK_IMAGES}:
        raise ValueError(f"Incomplete or repeated stages {tasks}")
    return tasks


def one(root, pattern):
    matches = list(root.glob(pattern))
    if len(matches) != 1 or not matches[0].is_file() or not matches[0].stat().st_size:
        raise ValueError(f"Expected one nonempty {pattern}")
    return matches[0]


def check_assignments(inputs, samples, contrasts, assay):
    # Match by ID since the upstream validator reorders the matrix columns.
    def rows(blob, sep):
        return list(csv.reader(io.StringIO(blob.decode()), delimiter=sep))

    if rows(inputs["samples.csv"], ",") != rows(samples, "\t"):
        raise ValueError("Unexpected sample assignments")
    # The workflow adds the study suffix to each ID and writes comparisons
    # in completion-independent order for Quarto.
    original = rows(inputs["contrasts.csv"], ",")
    wanted = sorted([key + "_study", *rest] for key, *rest in original[1:])
    checked = rows(contrasts, ",")
    if (
        not checked
        or checked[0] != [*original[0], "formula", "make_contrasts_str"]
        or any(len(row) != 7 or any(v not in ("", "null") for v in row[5:]) for row in checked[1:])
        or sorted(row[:5] for row in checked[1:]) != wanted
    ):
        raise ValueError("Unexpected report contrasts")
    original = rows(inputs["matrix.tsv"], "\t")
    checked = rows(assay, "\t")
    if not checked or sorted(checked[0]) != sorted(original[0]) or len(checked) != len(original):
        raise ValueError("Unexpected validated matrix")
    order = [checked[0].index(col) for col in original[0]]
    for row, source in zip(checked[1:], original[1:], strict=True):
        if (
            len(row) != len(order)
            or row[order[0]] != source[0]
            or any(float(row[i]) != float(x) for i, x in zip(order[1:], source[1:], strict=True))
        ):
            raise ValueError("Matrix values no longer match sample IDs")


def check_comparison(table, filtered, expected, sign):
    result = da.compare(table, expected, sign)
    selected = {g: v for g, v in expected.items() if abs(v[0]) >= 1 and v[2] <= 0.05}
    # Check the identities and values of all selected rows, even with identical counts.
    if da.compare(filtered, selected, sign)["counts"]["other"]:
        raise ValueError("Unexpected genes outside the display thresholds")
    return result


def check_plot(path):
    from PIL import Image

    with Image.open(path) as image:
        if (
            image.format != "PNG"
            or min(image.size) < 100
            or image.width * image.height > 40_000_000
        ):
            raise ValueError("Unexpected plot format")
        lo, hi = image.convert("L").getextrema()
        if lo == hi:
            raise ValueError("Blank plot")
        return image.size


def check_report_counts(html, expected):
    # The pinned Quarto template embeds separate Reactable widgets for raw and
    # adjusted counts. Match by tab and comparison label, never by row order.
    counts = {}
    for label, index in (("Adjusted", 2), ("Unadjusted", 1)):
        values = [v[0] for v in expected.values() if v[index] <= 0.05]
        up = sum(x >= 1 for x in values)
        down = sum(x <= -1 for x in values)
        wanted = {
            "Basal versus Luminal in condition": (up, down),
            "Luminal versus Basal in condition": (down, up),
        }
        tab = re.search(r'id="(tabset-\d+-\d+-tab)"[^>]*>' + label + "</a>", html)
        if not tab:
            raise ValueError(f"Missing {label} report tab")
        panel = html.partition(f'aria-labelledby="{tab[1]}"')[2].split('role="tabpanel"', 1)[0]
        widget = re.search(
            r'<script type="application/json" data-for="htmlwidget-[^"]+">([^\n]+?)</script>', panel
        )
        if not widget:
            raise ValueError(f"Missing {label} report counts")
        data = json.loads(widget[1])["x"]["tag"]["attribs"]["data"]
        rows = zip(data[".rownames"], data["up"], data["down"], strict=True)
        actual = {name.strip(): (higher, lower) for name, higher, lower in rows}
        if len(data[".rownames"]) != len(wanted) or actual != wanted:
            raise ValueError(f"Incorrect {label} report counts")
        counts[label] = {k: {"higher": u, "lower": d} for k, (u, d) in actual.items()}
    return counts


def check_report(report, bundle, tables, inputs, expected):
    # Never execute report JavaScript, extract the ZIP or deserialize R objects here.
    html = report.read_text()
    for marker in (
        "<html",
        "Differential analysis",
        "Exploratory analysis",
        "Basal",
        "Luminal",
        "</html>",
    ):
        if marker not in html:
            raise ValueError(f"Incomplete report, missing {marker}")
    counts = check_report_counts(html, expected)
    with zipfile.ZipFile(bundle) as z:
        paths = {Path(name).name: name for name in z.namelist() if not name.endswith("/")}
        if len(paths) != len([n for n in z.namelist() if not n.endswith("/")]) or z.testzip():
            raise ValueError("Duplicate or corrupt report bundle entries")
        if not {"differentialabundance_report.qmd", "params.yml"}.issubset(paths):
            raise ValueError("Missing report source or parameters")
        for table in tables:
            if table.name not in paths or z.read(paths[table.name]) != table.read_bytes():
                raise ValueError("Report and published results disagree")

        def read(name):
            if name not in paths:
                raise ValueError(f"Missing report input {name}")
            return z.read(paths[name])

        check_assignments(
            inputs,
            read("samples.sample_metadata.tsv"),
            read("generic_matrix.csv"),
            read("matrix.assay.tsv"),
        )
    return counts


def check_labels(folder, trace):
    # Inspect the actual command staged for each PNG. Running the default
    # release config can otherwise succeed with both levels set to "null".
    checked = set()
    with trace.open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if ":PLOT_DIFFERENTIAL " not in row["name"]:
                continue
            if not re.fullmatch(r"[0-9a-f]{2}/[0-9a-f]{6}", row["hash"]):
                raise ValueError("Invalid task hash")
            script = one(folder, "work/" + row["hash"] + "*/.command.sh").read_text()
            argv = shlex.split(script.replace("\\\n", " ").split("\n\n", 1)[0], comments=True)

            def arg(flag, args=argv):
                if args.count(flag) != 1 or args[-1] == flag:
                    raise ValueError(f"Missing or repeated {flag}")
                return args[args.index(flag) + 1]

            name = arg("--outdir")
            key = name.removesuffix("_study")
            if (
                name != key + "_study"
                or arg("--differential_file") != name + ".limma.results.tsv"
                or da.CONTRASTS.get(key) != (arg("--reference_level"), arg("--treatment_level"))
                or arg("--p_value_column") != "adj.P.Val"
                or arg("--fold_change_col") != "logFC"
                or float(arg("--fold_change_threshold")) != 2
                or float(arg("--p_value_threshold")) != 0.05
                or "--unlog_foldchanges" not in argv
            ):
                raise ValueError(f"Incorrect plot comparison for {name}")
            checked.add(key)
    if checked != set(da.CONTRASTS):
        raise ValueError("Missing volcano comparison")


def check_shiny(path, expected, connection):
    """Read the generated R object only inside the pinned, offline image."""
    code = """
x <- readRDS("/tmp/study.rds")
groups <- attr(x, "contrasts")
stats <- attr(unclass(x)[[1]], "contrast_stats")[[1]]
stopifnot(length(groups)==2, ncol(stats$fold_changes)==2)
for (i in seq_along(groups)) {
    g <- groups[[i]]
    writeLines(paste(g["id"],g["Group.1"],g["Group.2"],sep="|"))
    fc <- stats$fold_changes[[i]]
    table <- data.frame(feature_id=rownames(stats$fold_changes), logFC=sign(fc)*log2(abs(fc)),
                        P.Value=stats$pvals[[i]], adj.P.Val=stats$qvals[[i]])
    write.table(table,stdout(),quote=FALSE,row.names=FALSE,sep="\\t")
}
"""
    command = [
        "podman",
        *(["--connection", connection] if connection else []),
        "run",
        *da.LIMITS,
        "--platform=linux/amd64",
        "--env=HOME=/tmp",
        "--env=OPENBLAS_NUM_THREADS=1",
        "--entrypoint=/bin/bash",
        TASK_IMAGES["SHINYNGS_APP"],
        "-ec",
        'cat > /tmp/study.rds; Rscript --vanilla -e "$1"',
        "verify",
        code,
    ]
    output = subprocess.check_output(command, input=path.read_bytes(), timeout=45).decode()
    return compare_shiny(output, expected)


def compare_shiny(output, expected):
    lines = output.splitlines()
    size = len(expected) + 2
    if len(lines) != 2 * size:
        raise ValueError("Unexpected Shiny data dimensions")
    checks = {}
    for i in (0, size):
        name, ref, target = lines[i].split("|")
        key = name.removesuffix("_study")
        if key in checks or da.CONTRASTS.get(key) != (ref, target):
            raise ValueError("Unexpected Shiny contrast")
        checks[key] = da.compare(
            "\n".join(lines[i + 1 : i + size]), expected, 1 if key == "forward" else -1
        )
    return checks


def check_staging(folder, inputs):
    for name, contents in inputs.items():
        if (folder / name).read_bytes() != contents:
            raise ValueError(f"Changed workflow input {name}")
    if (folder / "local.config").read_text() != config():
        raise ValueError("Unexpected workflow configuration")
    log = (folder / ".nextflow.log").read_text()
    for name in ("samples.csv", "contrasts.csv"):
        if f"SchemaEvaluator - Validation of file '{name}' passed!" not in log:
            raise ValueError(f"Missing schema validation for {name}")


def check_run(folder, inputs, expected, connection=None):
    check_staging(folder, inputs)
    out = folder / "out"
    trace = one(out, "pipeline_info/execution_trace_*.txt")
    tasks = check_trace(trace)
    check_labels(folder, trace)
    tables = out / "tables/differential/generic_matrix"
    full = []
    comparisons = {}
    for contrast, sign in [("forward", 1), ("reverse", -1)]:
        table = one(tables, f"{contrast}_study.limma.results.tsv")
        filtered = one(tables, f"{contrast}_study.limma.results_filtered.tsv")
        annotated = one(tables, f"{contrast}_study_limma.annotated.tsv")
        da.compare(annotated.read_text(), expected, sign)
        full.append(table)
        comparisons[contrast] = check_comparison(
            table.read_text(), filtered.read_text(), expected, sign
        )
        reference, target = da.CONTRASTS[contrast]
        comparisons[contrast].update(
            reference=reference, target=target, table=str(table.relative_to(out))
        )
    plots = out / "plots"
    images = {}
    for contrast in da.CONTRASTS:
        p = one(plots, f"differential/generic_matrix/{contrast}_study/png/volcano.png")
        images[str(p.relative_to(out))] = check_plot(p)
    for kind in ("pca2d", "pca3d", "boxplot", "density", "sample_dendrogram", "mad_correlation"):
        p = one(plots, f"exploratory/generic_matrix/*/png/{kind}.png")
        images[str(p.relative_to(out))] = check_plot(p)
    one(out, "shinyngs_app/generic_matrix/study/app.R")
    shiny = check_shiny(
        one(out, "shinyngs_app/generic_matrix/study/data.rds"), expected, connection
    )
    report = one(out, "report/generic_matrix/*.html")
    bundle = one(out, "report/generic_matrix/*.zip")
    counts = check_report(report, bundle, full, inputs, expected)
    return {
        "pipeline": "nf-core/differentialabundance",
        "version": "2.0.0",
        "revision": da.REVISION,
        "profile": "generic_matrix,podman",
        "sourceSHA256": ARCHIVE[1],
        "workflowSHA256": hashlib.sha256((folder / WORKFLOW).read_bytes()).hexdigest(),
        "adaptations": [
            "Order Shiny tables by contrast ID",
            "Use contrast metadata for volcano labels",
        ],
        "configSHA256": hashlib.sha256((folder / "local.config").read_bytes()).hexdigest(),
        "images": TASK_IMAGES,
        "nextflow": VERSION,
        "nfSchema": "2.5.1",
        "nfSchemaSHA256": PLUGIN[1],
        "synthetic": True,
        "features": len(expected),
        "samples": len(inputs["samples.csv"].splitlines()) - 1,
        "thresholds": {"minAbsLogFC": 1, "maxBH": 0.05},
        "inputs": {k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()},
        "stages": tasks,
        "comparisons": comparisons,
        "reportCounts": counts,
        "shiny": shiny,
        "plots": images,
        "outputs": {
            str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.rglob("*"))
            if p.is_file()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--java-home", type=Path, default=os.environ.get("JAVA_HOME"), help="Java 21 home"
    )
    parser.add_argument("--connection", help="Rootless Podman connection")
    parser.add_argument(
        "--download", action="store_true", help="Fetch missing pinned assets and images"
    )
    args = parser.parse_args()
    if not args.java_home or not (args.java_home / "bin/java").is_file():
        parser.error("Set JAVA_HOME or use --java-home for a Java 21 runtime.")
    root = da.ROOT / "output" / "differentialabundance"
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="synthetic-", dir=root))
    print(f"Working directory {folder}", flush=True)
    inputs, expected = prepare(folder, args.download)
    run(folder, args.java_home, args.connection, args.download)
    report = check_run(folder, inputs, expected, args.connection)
    record = (json.dumps(report, indent=2) + "\n").encode()
    (folder / "verified.json").write_bytes(record)
    print(f"Checked {sum(report['stages'].values())} tasks. See {folder / 'verified.json'}")
    print("Optional development setting for /nfcore differentialabundance")
    print(f"SOLVIO_EXPRESSION_EXAMPLE={folder.name}@{hashlib.sha256(record).hexdigest()}")


if __name__ == "__main__":
    main()
