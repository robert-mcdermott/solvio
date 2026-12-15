// Numeric inputs are always staged as a file. Only a fixed script runs.
process ESTIMATE {
    publishDir "${workflow.launchDir}/results", mode: 'copy'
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
    uv run --offline --no-sync --project /analysis /analysis/histogram.py figure.png < $rows
    """
}

workflow {
    rows = file("${workflow.launchDir}/rows.json")
    estimate = ESTIMATE(rows)
    HISTOGRAM(rows, estimate)
}
