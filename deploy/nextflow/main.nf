// Fixed synthetic input. Share the exact analysis scripts with the offline runner.
process PROJECT {
    input:
    path table

    output:
    path 'rows.json'

    script:
    """
    uv run --offline --no-sync --project /analysis /rehearsal/project.py $table > rows.json
    """
}

process ESTIMATE {
    input:
    path rows

    output:
    path 'estimate.json'

    script:
    """
    uv run --offline --no-sync --project /analysis /analysis/bootstrap.py < $rows > estimate.json
    """
}

process HISTOGRAM {
    publishDir "${workflow.launchDir}/results", mode: 'copy'

    input:
    path rows
    path estimate

    output:
    path 'figure.png'

    script:
    """
    test -s $estimate
    if test -f "${workflow.launchDir}/interrupt-plot"; then exit 42; fi
    uv run --offline --no-sync --project /analysis /analysis/histogram.py figure.png < $rows
    """
}

workflow {
    rows = PROJECT(file("${projectDir}/fatigue.csv"))
    estimate = ESTIMATE(rows)
    HISTOGRAM(rows, estimate)
}
