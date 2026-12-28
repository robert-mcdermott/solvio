import random

import pytest

from solvio import code_scales


def sheet(value, *, features=60, samples=30, extra=False):
    names = [f"P{i:03}" for i in range(features)]
    rows = [",".join(["sample", *names, *(["age"] if extra else [])])]
    for s in range(samples):
        cells = [f"{value():.3f}" for _ in names]
        rows.append(",".join([f"S{s}", *cells, *(["61"] if extra else [])]))
    return "\n".join(rows).encode()


PICK = random.Random(3)
LOG2 = "model = fit(np.log2(d[proteins]))"


def test_logs_of_logged_values_are_questioned():
    data = sheet(lambda: PICK.gauss(22, 2), extra=True)
    low, middle, high = code_scales.logged("p.csv", data)
    assert 10 < low < 21 < middle < 23 < high < 35
    (told,) = code_scales.advice(LOG2, {"p.csv": data})
    assert "The values of p.csv lie between" in told and "far too small" in told
    assert code_scales.advice("x <- log2(as.matrix(d))", {"p.csv": data})
    # Genes in rows and a few samples in columns.
    rows = "\n".join(
        f"g{i}," + ",".join(f"{PICK.gauss(7, 2):.2f}" for _ in range(6)) for i in range(300)
    )
    assert code_scales.logged("g.csv", f"gene,{','.join('abcdef')}\n{rows}".encode())


@pytest.mark.parametrize(
    "program",
    [
        "y = -np.log10(p)",
        "# np.log2(d) isn't needed\nfit(d)",
        "import logging\nlogging.info('x')",
        "",
    ],
)
def test_programs_that_take_no_logs_of_measurements_are_left_alone(program):
    assert not code_scales.advice(program, {"p.csv": sheet(lambda: PICK.gauss(22, 2))})


@pytest.mark.parametrize(
    "value",
    [
        lambda: PICK.lognormvariate(9, 2),  # raw intensities
        lambda: PICK.gauss(0, 1),  # standardized
        lambda: PICK.random(),  # proportions
        lambda: float(PICK.randint(0, 30)),  # small counts
    ],
)
def test_other_scales_are_not_mistaken_for_logs(value):
    assert code_scales.logged("p.csv", sheet(value)) is None


def test_ordinary_tables_are_not_mistaken_for_logs():
    def row(i):
        age, bmi = PICK.gauss(60, 9), PICK.gauss(27, 3)
        glucose, pressure = PICK.gauss(5, 1), PICK.gauss(130, 9)
        return f"{i},{age:.0f},{bmi:.1f},{glucose:.1f},{pressure:.0f}"

    table = "id,age,bmi,glucose,sbp\n" + "\n".join(map(row, range(600)))
    assert code_scales.logged("t.csv", table.encode()) is None
    assert code_scales.logged("t.txt", b"x") is None
    assert code_scales.advice(LOG2, None) == []
