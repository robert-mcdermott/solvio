"""Offline checks for the fixed end-to-end run and its published artifacts."""

import json
import zipfile

import pytest
from PIL import Image

from benchmarks import differentialabundance_full as full

SAMPLES = b"sample,condition\nLuminal_1,Luminal\nBasal_1,Basal\n"
INPUTS = {
    "samples.csv": SAMPLES,
    "contrasts.csv": b"id,variable,reference,target,blocking\nforward,condition,Luminal,Basal,\nreverse,condition,Basal,Luminal,\n",
    "matrix.tsv": b"feature_id\tBasal_1\tLuminal_1\nA\t5.00\t3.25\n",
}
CONTRASTS = (
    b"id,variable,reference,target,blocking,formula,make_contrasts_str\n"
    b"reverse_study,condition,Basal,Luminal,,null,null\n"
    b"forward_study,condition,Luminal,Basal,,null,null\n"
)
ASSAY = b"feature_id\tLuminal_1\tBasal_1\nA\t3.25\t5\n"
HEADER = "feature_id\tlogFC\tP.Value\tadj.P.Val\n"
HIGH = "A\t2\t0.01\t0.02\n"
LOW = "B\t-1.2\t0.4\t0.4\n"


def test_only_pinned_images_and_serial_offline_tasks():
    text = full.config()
    assert len(set(full.TASK_IMAGES.values())) == 7
    assert len(full.TASK_IMAGES) == 10
    for task, image in full.TASK_IMAGES.items():
        assert "@sha256:" in image
        assert f"withName: '{task}' {{ container = '{image}' }}" in text
    for flag in (
        "--network=none",
        "--pull=never",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "executor.queueSize = 1",
    ):
        assert flag in text
    assert "meta.params.reference" not in text


def test_staging_requires_schema_validation_and_unchanged_inputs(tmp_path):
    for name, content in INPUTS.items():
        (tmp_path / name).write_bytes(content)
    (tmp_path / "local.config").write_text(full.config())
    log = tmp_path / ".nextflow.log"
    csv_pass = "SchemaEvaluator - Validation of file 'samples.csv' passed!\n"
    log.write_text(csv_pass)
    with pytest.raises(ValueError, match="contrasts.csv"):
        full.check_staging(tmp_path, INPUTS)
    log.write_text(csv_pass + csv_pass.replace("samples.csv", "contrasts.csv"))
    full.check_staging(tmp_path, INPUTS)
    (tmp_path / "matrix.tsv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="matrix.tsv"):
        full.check_staging(tmp_path, INPUTS)


def test_check_every_process_and_digest(tmp_path):
    trace = tmp_path / "trace"
    twice = [
        "CSVTK_JOIN",
        "CUSTOM_FILTERDIFFERENTIALTABLE",
        "LIMMA_DIFFERENTIAL",
        "PLOT_DIFFERENTIAL",
    ]
    rows = ["name\tstatus\texit\tcontainer\n"] + [
        f"PIPE:{task} (study)\tCOMPLETED\t0\t{full.TASK_IMAGES[task]}\n"
        for task in [*full.TASK_IMAGES, *twice]
    ]
    trace.write_text("".join(rows))
    assert sum(full.check_trace(trace).values()) == 14
    for broken in (
        rows[:-1],
        rows + [rows[1]],
        [*rows[:-1], rows[-1].replace("COMPLETED", "FAILED")],
        [*rows[:-1], rows[-1].replace("@sha256:", ":latest")],
    ):
        trace.write_text("".join(broken))
        with pytest.raises(ValueError):
            full.check_trace(trace)


def test_check_staged_commands_rejects_missing_reference(tmp_path):
    trace = tmp_path / "trace"
    records = "name\thash\n"
    for i, (key, (reference, target)) in enumerate(full.da.CONTRASTS.items()):
        records += f"PIPE:PLOT_DIFFERENTIAL ({key}_study)\ta{i}/bbbbbb\n"
        dest = tmp_path / "work" / f"a{i}" / "bbbbbbcc"
        dest.mkdir(parents=True)
        script = dest / ".command.sh"
        script.write_text(
            "#!/bin/bash\ndifferential_plots.R \\\n"
            f"--outdir {key}_study --differential_file {key}_study.limma.results.tsv \\\n"
            f'--reference_level "{reference}" --treatment_level "{target}" '
            "--p_value_column adj.P.Val --fold_change_col logFC --fold_change_threshold 2 "
            "--p_value_threshold 0.05 --unlog_foldchanges\n\n# task metadata"
        )
    trace.write_text(records)
    full.check_labels(tmp_path, trace)
    script.write_text(script.read_text().replace('level "Basal"', 'level "null"'))
    with pytest.raises(ValueError, match="plot comparison"):
        full.check_labels(tmp_path, trace)


def test_check_report_inputs_by_sample_and_contrast():
    samples = SAMPLES.replace(b",", b"\t")
    full.check_assignments(INPUTS, samples, CONTRASTS, ASSAY)
    for a, b, c in (
        (samples, CONTRASTS, ASSAY.replace(b"3.25\t5", b"5\t3.25")),
        (samples, CONTRASTS.replace(b"Basal,Luminal", b"Luminal,Basal"), ASSAY),
        (samples.replace(b"_1\tBasal", b"_1\tLuminal"), CONTRASTS, ASSAY),
    ):
        with pytest.raises(ValueError):
            full.check_assignments(INPUTS, a, b, c)


def test_filtered_table_cannot_substitute_same_number_of_features():
    expected = {"A": (2, 0.01, 0.02), "B": (-1.2, 0.4, 0.4)}
    table = HEADER + LOW + HIGH
    assert full.check_comparison(table, HEADER + HIGH, expected, 1)["counts"]["higher"] == 1
    with pytest.raises(ValueError):
        full.check_comparison(table, HEADER + LOW, expected, 1)


def report_panel(number, label, up, down):
    data = {
        ".rownames": ["Luminal versus Basal in condition ", "Basal versus Luminal in condition "],
        "up": [down, up],
        "down": [up, down],
    }
    body = json.dumps({"x": {"tag": {"attribs": {"data": data}}}})
    tab = f"tabset-5-{number}-tab"
    return (
        f'<a id="{tab}">{label}</a><div role="tabpanel" aria-labelledby="{tab}">'
        f'<script type="application/json" data-for="htmlwidget-{number}">{body}</script></div>'
    )


def test_report_checks_both_tabs_and_directions():
    expected = {"A": (2, 0.01, 0.02), "B": (-1.2, 0.04, 0.06)}
    adjusted = report_panel(1, "Adjusted", 1, 0)
    raw = report_panel(2, "Unadjusted", 1, 1)
    full.check_report_counts(raw + adjusted, expected)
    for broken in (
        raw,
        raw + report_panel(1, "Adjusted", 0, 1),
        adjusted + report_panel(2, "Unadjusted", 1, 0),
    ):
        with pytest.raises(ValueError, match="report"):
            full.check_report_counts(broken, expected)


def test_bundle_matches_published_table(tmp_path):
    table = tmp_path / "forward_study.limma.results.tsv"
    table.write_text(HEADER + HIGH)
    report = tmp_path / "report.html"
    expected = {"A": (2, 0.01, 0.02)}
    report.write_text(
        "<html>Differential analysis Exploratory analysis"
        + report_panel(1, "Adjusted", 1, 0)
        + report_panel(2, "Unadjusted", 1, 0)
        + "</html>"
    )
    bundle = tmp_path / "report.zip"
    with zipfile.ZipFile(bundle, "w") as z:
        for name, content in {
            table.name: table.read_bytes(),
            "params.yml": b"example",
            "differentialabundance_report.qmd": b"example",
            "samples.sample_metadata.tsv": SAMPLES.replace(b",", b"\t"),
            "generic_matrix.csv": CONTRASTS,
            "matrix.assay.tsv": ASSAY,
        }.items():
            z.writestr("inputs/" + name, content)
    full.check_report(report, bundle, [table], INPUTS, expected)
    table.write_text(HEADER + LOW)
    with pytest.raises(ValueError, match="disagree"):
        full.check_report(report, bundle, [table], INPUTS, expected)
    report.write_text("<html></html>")
    with pytest.raises(ValueError, match="Incomplete"):
        full.check_report(report, bundle, [table], INPUTS, expected)


def test_blank_plot_is_not_a_result(tmp_path):
    png = tmp_path / "volcano.png"
    image = Image.new("RGB", (300, 200), "white")
    image.save(png)
    with pytest.raises(ValueError, match="Blank"):
        full.check_plot(png)
    image.putpixel((10, 10), (0, 0, 0))
    image.save(png)
    assert full.check_plot(png) == (300, 200)


def test_shiny_data_detects_a_positional_swap_even_when_probabilities_match():
    expected = {"A": (2, 0.01, 0.02)}
    forward = "forward_study|Luminal|Basal\n" + HEADER
    reverse = "reverse_study|Basal|Luminal\n" + HEADER
    negative = HIGH.replace("A\t2", "A\t-2")
    good = reverse + negative + forward + HIGH
    assert full.compare_shiny(good, expected)["reverse"]["counts"]["lower"] == 1
    with pytest.raises(ValueError, match="logFC mismatch"):
        full.compare_shiny(reverse + HIGH + forward + negative, expected)
    with pytest.raises(ValueError, match="contrast"):
        full.compare_shiny(good.replace("Basal|Luminal", "Luminal|Basal"), expected)


def test_shiny_alignment_only_for_exact_workflow(tmp_path):
    source = tmp_path / full.WORKFLOW
    source.parent.mkdir(parents=True)
    source.write_text("arbitrary workflow")
    with pytest.raises(ValueError, match="revision"):
        full.align_shiny(tmp_path)
    assert source.read_text() == "arbitrary workflow"
