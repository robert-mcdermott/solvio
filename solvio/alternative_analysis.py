"""Validate bounded browser refits and derive the interpretation from aggregate results."""

from math import fsum, isclose, sqrt
from typing import Annotated, Literal

from pydantic import Field

from .analysis_records import Digest, Settings
from .chat_figures import FIGURE, Number, check_t_interval
from .outcome_review import checked_curve

Count = Annotated[int, Field(ge=0, le=50000)]
Z = 1.959963984540054


class Proposal(Settings):
    kind: Literal["proposal"]
    input: Digest


class Changes(Settings):
    n: int = Field(ge=5, le=10000)
    mean: Number
    variance: float = Field(gt=0, le=1e100)


class Summary(Settings):
    groups: list[Changes] = Field(min_length=1, max_length=2)
    critical: Number

    def contrast(self):
        v = [g.variance / g.n for g in self.groups]
        total = fsum(v)
        df = total**2 / fsum(x * x / (g.n - 1) for x, g in zip(v, self.groups, strict=True))
        if not check_t_interval(self.critical, df):
            raise ValueError
        estimate = self.groups[-1].mean - (self.groups[0].mean if len(v) == 2 else 0)
        return estimate, self.critical * sqrt(total)


class Longitudinal(Settings):
    kind: Literal["longitudinal"]
    input: Digest
    slopes: Summary
    paired: Summary


class Window(Settings):
    estimate: float = Field(ge=0, le=1e100)
    variance: float = Field(ge=0, le=1e100)


class Survival(Settings):
    kind: Literal["survival"]
    input: Digest
    groups: list[Annotated[list[Window], Field(min_length=2, max_length=2)]] = Field(
        min_length=1, max_length=4
    )


class Counts(Settings):
    tested: Count
    original: Count
    alternative: Count
    same: Count
    reversed: Count


class Molecular(Settings):
    kind: Literal["volcano", "proteomics"]
    input: Digest
    counts: Counts


Review = Annotated[Proposal | Longitudinal | Survival | Molecular, Field(discriminator="kind")]


def interval(estimate, half):
    return (
        f"{estimate:.5g} [{estimate - half:.5g}, {estimate + half:.5g}]"
        if half
        else f"{estimate:.5g} [uncertainty unavailable]"
    )


def conclusion(values):
    if any(not w for _, w in values):
        return (
            "Uncertainty could not be estimated for every check. Withhold a directional conclusion."
        )
    if min(x for x, _ in values) < 0 < max(x for x, _ in values):
        return "The point estimates reverse direction. A single directional conclusion would be misleading."
    if all(abs(x) > w for x, w in values):
        direction = "positive" if values[0][0] > 0 else "negative"
        return f"All checked estimates are {direction} and their intervals exclude zero. This pattern holds under the tested choices."
    if any(abs(x) > w for x, w in values):
        return "Whether the interval excludes zero depends on the analysis. Treat a directional finding as sensitive."
    return "All intervals include zero. The direction remains uncertain and this does not establish equivalence."


def longitudinal(f, r):
    if f.kind == "mixed":
        _, value, var = f.contrast()
        baseline = value, Z * sqrt(var)
        sizes = [a.n for a in f.arms]
        start, end = f.times[0], f.times[-1]
    elif f.kind == "trajectory":
        baseline = f.effect, f.half
        sizes = [g.n for g in f.groups]
        start, end = f.interval
    else:
        raise ValueError
    ns = [g.n for g in r.paired.groups]
    if ns != [g.n for g in r.slopes.groups] or any(n > m for n, m in zip(ns, sizes, strict=True)):
        raise ValueError
    if f.kind == "mixed":
        # Scheduled models require complete baseline. Reconstruct the paired change
        # when the saved summaries identify the baseline mean among completers.
        for arm, changes in zip(f.arms, r.paired.groups, strict=True):
            first, last = arm.visits[0], arm.visits[-1]
            if changes.n != last.n:
                raise ValueError
            initial = first.mean if last.n == arm.n else None
            if arm.baselineMeans:
                initial = arm.baselineMeans[1]
            if initial is not None and not isclose(
                last.mean - initial, changes.mean, rel_tol=1e-7, abs_tol=1e-9
            ):
                raise ValueError
    slope, pair = r.slopes.contrast(), r.paired.contrast()
    description = "second minus first group change" if len(ns) == 2 else "mean change"
    return [
        f"I compared the fitted {description} from {start:g} to {end:g} with two estimates that weight each participant equally. Both require measurements at the endpoints.",
        "| Analysis | Participants | Change [95% interval] |\n|---|---:|---:|\n"
        f"| Original fitted model | {sum(sizes)} | {interval(*baseline)} |\n"
        f"| Individual linear trends over the interval | {sum(ns)} | {interval(*slope)} |\n"
        f"| Paired endpoint differences | {sum(ns)} | {interval(*pair)} |",
        "**Revised conclusion.** " + conclusion([baseline, slope, pair]),
        f"{sum(sizes) - sum(ns)} participants lacked a measured endpoint. "
        + (
            "The comparison changes who contributes as well as how change is estimated. "
            if sizes != ns
            else ""
        )
        + "Individual trends use observed visits within the window. Intervals use Student t for one group or Welch for two. The two checks reuse participants and may agree by construction, especially with only two visits.",
    ]


def jackknife(curve, end, competing):
    """Independent O(steps) verification using conditional suffix areas after each exit."""
    steps = [s for s in curve.steps if s.time < end]
    suffix = {}
    loss = 0
    for s in reversed(steps):
        suffix[s.time] = loss
        d = s.events
        other = s.incidence.competing if competing else 0
        loss = ((end - s.time) * d + (s.risk - d - other) * loss) / s.risk
    estimate = loss if competing else end - loss
    prefix = 0
    alive = 1
    deleted = []
    for s in steps:
        # A subject deleted at time t was also absent from every earlier risk set.
        n = s.risk - 1
        d = s.events
        other = s.incidence.competing if competing else 0
        for count, events, exits in (
            (d, d - 1, d + other - 1),
            (other, d, d + other - 1),
            (s.censored, d, d + other),
        ):
            if count:
                tail = ((end - s.time) * events + (n - exits) * suffix[s.time]) / n
                deleted.append((count, prefix + alive * tail))
        prefix += alive * d * (end - s.time) / n
        alive *= (n - d - other) / n
    remaining = curve.n - sum(count for count, _ in deleted)
    deleted.append((remaining, prefix))
    mean = fsum(n * x for n, x in deleted) / curve.n
    variance = (curve.n - 1) / curve.n * fsum(n * (x - mean) ** 2 for n, x in deleted)
    return estimate, variance


def survival(f, r, settings):
    if f.kind != "survival":
        raise ValueError
    end = min(max((s.time for s in c.steps if s.risk >= 10), default=0) for c in f.curves)
    if end <= 0:
        raise ValueError
    table = ["| Horizon | Plot group | Restricted time [95% interval] |", "|---|---|"]
    contrasts = []
    for j, t in enumerate([end / 2, end]):
        points = []
        for i, (curve, windows) in enumerate(zip(f.curves, r.groups, strict=True), 1):
            checked_curve(curve)
            x, v = jackknife(curve, t, bool(f.competing))
            if not isclose(x, windows[j].estimate, rel_tol=1e-7, abs_tol=1e-10) or not isclose(
                v, windows[j].variance, rel_tol=1e-6, abs_tol=1e-10
            ):
                raise ValueError
            points.append((x, v))
            table.append(f"| {t:g} {f.unit} | {i} | {interval(x, Z * sqrt(v))} |")
        if len(points) == 2:
            (a, u), (b, v) = points
            diff = (b - a, Z * sqrt(u + v) if min(u, v) > 0 else 0)
            contrasts.append(diff)
            table.append(f"| {t:g} {f.unit} | Second minus first | {interval(*diff)} |")
    label = (
        "mean time lost to the target event accounting for competing events"
        if f.competing
        else "mean survival time"
    )
    context = []
    if len(contrasts) == 2 and not f.competing and f.hazards:
        reference = (settings["plan"].get("comparison") or {}).get("reference")
        term = f.hazards[0].terms[0]
        if (
            reference in (f.curves[0].name, f.curves[1].name)
            and term.name
            == next(c.name for c in f.curves if c.name != reference) + " vs " + reference
        ):
            hr, lower, upper = (
                (term.hr, term.lower, term.upper)
                if reference == f.curves[0].name
                else (1 / term.hr, 1 / term.upper, 1 / term.lower)
            )
            comparison = (
                "The point estimates are directionally compatible."
                if all(x * (1 - hr) > 0 for x, _ in contrasts)
                else "The directions do not consistently align. Review time dependence and adjustment."
            )
            context.append(
                f"The original Cox hazard ratio for the second group relative to the first was {hr:.5g} [{lower:.5g}, {upper:.5g}]. Lower event hazard corresponds to longer survival. {comparison}"
            )
    return [
        *context,
        f"I integrated the unadjusted curves to estimate restricted {label} in {f.unit}. I refitted after deleting each participant once to check uncertainty.",
        "\n".join(table),
        "**Revised conclusion.** "
        + (
            conclusion(contrasts)
            if contrasts
            else "These are descriptive group estimates. No pairwise contrast was selected."
        ),
        "The later horizon is the earliest group limit with at least ten at risk before a recorded step. Both horizons were held fixed during deletion. Approximate normal jackknife intervals assume independent participants and non-informative censoring. Absolute time and adjusted hazard ratios answer different questions.",
    ]


def molecular(f, r, settings):
    c = r.counts
    shared = c.same + c.reversed
    if (
        f.kind != r.kind
        or shared > min(c.original, c.alternative)
        or c.original + c.alternative - shared > c.tested
    ):
        raise ValueError
    if f.kind == "volcano":
        tested = f.overview.tested if f.overview else len(f.genes)
        hits = sum(
            g.adjusted <= f.alpha and g.effect != 0 and abs(g.effect) >= f.minimum for g in f.genes
        )
        if f.overview:
            hits += sum(a + b for _, _, a, b in f.overview.bins)
        if c.original != hits or c.tested != tested or c.reversed:
            raise ValueError
        method = settings["plan"]["method"]
        if f.correction != settings["plan"]["correction"]:
            raise ValueError
        if method == "moderated" or (method == "welch" and tested >= 10):
            before, after = (
                ("moderated", "Welch") if method == "moderated" else ("Welch", "moderated")
            )
            note = f"I replaced {before} tests with {after} tests to check sensitivity to variance estimation. The group means and {f.correction} adjustment stay fixed."
        else:
            if (f.correction == "BH" and c.same != c.alternative) or (
                f.correction == "Bonferroni" and c.same != c.original
            ):
                raise ValueError
            other = "Bonferroni" if f.correction == "BH" else "BH"
            note = f"I replaced {f.correction} with {other} adjustment across the same tests. They control different error rates. This changes multiplicity control only."
        note += f" Both use adjusted p ≤ {f.alpha:g} and absolute log₂ fold change ≥ {f.minimum:g} with nonzero change."
    else:
        hits = sum(p.adjusted <= 0.05 and p.effect != 0 for p in f.proteins)
        if c.tested != f.tested or not hits <= c.original <= hits + f.tested - len(f.proteins):
            raise ValueError
        note = "I subtracted each sample’s observed median log₂ intensity and repeated Welch tests with BH adjustment at 0.05. Centering checks sample offsets but can also remove a genuine global shift. Missing values remain absent."
    if c.reversed:
        verdict = "Some hits reverse direction. Check preprocessing before interpreting those differences."
    elif not c.original and not c.alternative:
        verdict = "Neither method identified hits. Small or imprecise effects remain possible."
    elif not c.alternative:
        verdict = "No original hit survives the alternative. Treat the original hit list as sensitive to the method."
    elif not c.original:
        verdict = "Hits appear only under the alternative. Treat them as exploratory."
    elif not c.same:
        verdict = "The two hit lists do not overlap. No feature meets both sets of criteria."
    elif c.same == c.original == c.alternative:
        verdict = "The hit set and directions persist under this check."
    else:
        verdict = "Hit membership depends on the analysis. Prioritize shared, directionally consistent hits for follow-up."
    return [
        note,
        f"Across {c.tested} tests, the original analysis identified {c.original} hits and the alternative identified {c.alternative}.",
        "| Comparison | Features |\n|---|---:|\n"
        f"| Same direction in both | {c.same} |\n| Opposite directions | {c.reversed} |\n"
        f"| Original only | {c.original - shared} |\n| Alternative only | {c.alternative - shared} |",
        "**Revised conclusion.** "
        + verdict
        + " The same data were reused. Independent replication remains open.",
    ]


def propose(f, settings):
    if f.kind == "survival":
        if any(not any(s.time > 0 and s.risk >= 10 for s in c.steps) for c in f.curves):
            raise ValueError
        if f.competing:
            return "Competing events prevent the target from occurring first. Compare restricted time lost to the target using cumulative incidence at two supported horizons, with participant jackknife intervals."
        issue = any(v and v.p < 0.05 for h in f.hazards or [] for v in h.ph or [])
        return (
            ("A proportionality diagnostic warrants review. " if issue else "")
            + "Check whether the time horizon changes the interpretation. Integrate the survival curves at two supported times and refit after deleting each participant in turn for jackknife intervals."
        )
    if f.kind in ("mixed", "trajectory"):
        return "To test dependence on the fitted trajectory, compare participant-specific linear trends and paired endpoint differences over the fitted window. Count exclusions because missing visits can change the population."
    if f.kind == "volcano":
        method = settings["plan"]["method"]
        if method == "import" or (method == "welch" and len(f.genes) < 10):
            return "Compare BH and Bonferroni adjustments. The saved input has imported estimates or too few genes for variance moderation."
        return "Test sensitivity to variance estimation by switching between Welch and moderated tests. Keep the original contrast, thresholds and testing family fixed."
    return "Check whether sample-wide intensity offsets could affect the hits. Center each sample at its observed median and repeat the same tests, preserving missing entries."


def answer(saved, r):
    if not saved or saved["chart"]["synthetic"] is not False or "pipelineResult" in saved:
        raise ValueError
    f = FIGURE.validate_python(saved["figure"])
    settings = {}
    kind = {
        "mixed": "longitudinal",
        "trajectory": "longitudinal",
        "survival": "survival",
        "volcano": "volcano",
        "proteomics": "proteomics",
    }.get(f.kind)
    if not kind or r.kind not in ("proposal", kind):
        raise ValueError
    if kind == "proteomics":
        if f.kind != "proteomics" or not f.recheck or r.input != f.recheck.input:
            raise ValueError
    else:
        run = saved["run"]
        settings = run["settings"]
        if (
            r.input != run["input"]
            or settings["kind"]
            != {"volcano": "expression", "longitudinal": "mixed", "survival": "survival"}[kind]
            or settings["plan"].get("external")
            or len(run.get("files") or []) > 1
        ):
            raise ValueError
    if r.kind == "proposal":
        rationale = propose(f, settings)
        return (
            "## Proposed sensitivity analysis\n\n"
            + rationale
            + "\n\nNo file opened or model called. Say “Run it” to test this on the original data."
        )
    lines = (
        survival(f, r, settings)
        if r.kind == "survival"
        else longitudinal(f, r)
        if r.kind == "longitudinal"
        else molecular(f, r, settings)
    )
    return "\n\n".join(
        [
            "## Alternative analysis",
            *lines,
            "Browser replay · Original preserved · Exploratory checks on the same data.",
        ]
    )
