"""Render complete measurements or within-row differences from a numeric input JSON file."""

import base64
import io
import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.ticker import MaxNLocator


def render(rows):
    paired = len(rows[0]) == 2
    values = [r[1] - r[0] if paired else r[0] for r in rows if None not in r]
    n = len(values)
    bins = min(30, math.ceil(math.sqrt(n))) if min(values) != max(values) else 1
    fig, ax = plt.subplots(figsize=(6, 3), dpi=300)
    fig.subplots_adjust(left=0.14, bottom=0.23, top=0.80, right=0.94)
    title = "Within-pair changes" if paired else "Observed measurements"
    fig.text(0.14, 0.88, title, color="#142d35", fontsize=12, weight="bold")
    fig.text(0.94, 0.88, f"n = {n:,}", ha="right", color="#45616b", fontsize=10)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dce6e9", linewidth=0.6)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
    sns.histplot(
        x=values,
        bins=bins,
        stat="count",
        color="#087970",
        alpha=0.87,
        edgecolor="white",
        linewidth=0.6,
        ax=ax,
    )
    ax.set(xlabel="Change (after − before)" if paired else "Value", ylabel="Count")
    ax.tick_params(labelsize=8, length=0, colors="#45616b")
    for label in [ax.xaxis.label, ax.yaxis.label]:
        label.set_color("#142d35")
        label.set_size(9)
    sns.despine(ax=ax, left=True, bottom=True)
    image = io.BytesIO()
    fig.savefig(image, format="png")
    plt.close(fig)
    return base64.b64encode(image.getvalue()).decode("ascii")


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(base64.b64decode(render(json.load(sys.stdin))))
