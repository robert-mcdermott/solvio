"""Helpers embedded in the exported notebook. Only the numeric input is read from disk."""

import hashlib
import json
import struct
import sys
from pathlib import Path


def read_input(filename, expected_sha256, python_version):
    if sys.version.split()[0] != python_version:
        raise RuntimeError(f"Use Python {python_version} from the included pyproject.toml.")
    try:
        with Path(filename).open("rb") as stream:
            data = stream.read(1_048_577)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"Place the separate Numeric input download here as {filename}."
        ) from None
    if len(data) > 1_048_576 or hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("Numeric input checksum differs. Use the unchanged download for this run.")
    return json.loads(data)


def check_result(result, expected_digest):
    # Hash the counts, estimate and any interval endpoints in order, without decimal rounding.
    numbers = [result["included"], result["excluded"], result["estimate"]]
    numbers.extend(result["interval95"] or [])
    encoded = b"".join(struct.pack(">d", value or 0.0) for value in numbers)
    if hashlib.sha256(encoded.hex().encode("ascii")).hexdigest() != expected_digest:
        raise ValueError("Result differs from the recorded run. Check the code and environment.")


def show_result(rows, result, method, display):
    interval = result["interval95"]
    estimate = result["estimate"]
    bounds = " to ".join(map(str, interval)) if interval else "Collapsed"
    counts = f"{result['included']} complete, {result['excluded']} excluded"
    summary = f"{method} = {estimate} | 95% percentile interval = {bounds} | {counts}"
    print("Input and result match the recorded checksums.")
    table = (
        "<table><thead><tr><th>Method</th><th>Estimate</th><th>95% percentile interval</th>"
        "<th>Rows</th></tr></thead>"
        f"<tbody><tr><td>{method}</td><td>{estimate}</td><td>{bounds}</td><td>{counts}</td></tr></tbody></table>"
    )
    display({"text/html": table, "text/plain": summary}, raw=True)

    # Rebuild the observation strip with the same deterministic row offsets as Solvio.
    points = [
        (i, row[-1] - row[0] if len(row) == 2 else row[0])
        for i, row in enumerate(rows, 1)
        if None not in row
    ]
    values = [value for _, value in points]
    low, high = min(values), max(values)

    def x(value):
        return 320 if low == high else 46 + 548 * ((value - low) / (high - low))

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 188" width="640" '
        'font-family="sans-serif" font-size="13" fill="#30545d" role="img">',
        f"<title>{summary}</title>",
        '<rect width="640" height="188" fill="white"/>',
        f'<text x="20" y="23">{method} · n = {len(points)}</text>',
        '<path d="M46 138H594" stroke="#bed2d5"/>',
    ]
    radius, opacity = (2.5, 0.36) if len(points) > 250 else (4.5, 0.72)
    for index, value in points:
        svg.append(
            f'<circle cx="{x(value)}" cy="{45 + index * 19 % 37}" r="{radius}" '
            f'opacity="{opacity}" fill="#388caa"><title>Row {index} · {value}</title></circle>'
        )
    if len(rows[0]) == 2 and low < 0 < high:
        svg.append(f'<path d="M{x(0)} 37V134" stroke="#747681" stroke-dasharray="3 3"/>')
    if interval:
        left, right = map(x, interval)
        svg.append(
            f'<path d="M{left} 99v20m0 -10H{right}m0 -10v20" '
            'stroke="#087970" stroke-width="3" fill="none"/>'
        )
    svg.append(f'<circle cx="{x(estimate)}" cy="109" r="7" fill="#095953" stroke="white"/>')
    ticks = [(320, low, "middle")] if low == high else [(46, low, "start"), (594, high, "end")]
    if low != high:
        for fraction in (0.25, 0.5, 0.75):
            value = low + (high - low) * fraction
            if len(f"{value:.5g}") <= 8:
                position = 46 + 548 * fraction
                ticks.append((position, value, "middle"))
                svg.append(f'<path d="M{position} 138v4" stroke="#80a3aa"/>')
    for position, value, anchor in ticks:
        svg.append(f'<text x="{position}" y="157" text-anchor="{anchor}">{value:.5g}</text>')
    label = " to ".join(f"{v:.5g}" for v in interval) if interval else "collapsed"
    svg.append(
        f'<text x="320" y="179" text-anchor="middle">Estimate {estimate:.5g} · '
        f"95% interval {label}</text></svg>"
    )
    display({"image/svg+xml": "".join(svg), "text/plain": summary}, raw=True)
