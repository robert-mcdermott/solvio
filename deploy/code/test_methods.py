"""Solvio's tested methods against planted answers and published reference values.

uv run --locked --with numpy,pandas,scipy,scikit-learn,seaborn,umap-learn \
  python -m pytest -q deploy/code/test_methods.py
"""

import importlib.util
import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("seaborn")

SOURCE = Path(__file__).resolve().parents[2] / "solvio" / "methods" / "v1.py"
spec = importlib.util.spec_from_file_location("solvio_v1", SOURCE)
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)


@pytest.fixture
def study(tmp_path, monkeypatch):
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    return v1.Study()


def put(name, table):
    text = table if isinstance(table, str) else table.to_csv(index=False)
    (Path("in") / name).write_text(text)
    return name


def saved(study):
    study.covers("the question", "with the method")
    study.save()
    return json.loads((Path("out") / "result.json").read_text())


def values(result):
    return {e["name"]: e["value"] for e in result["estimates"]}


def p_of(result, name):
    return next(e["p"] for e in result["estimates"] if e["name"] == name)


def cohort(seed=1, n=48, genes=200):
    """Batch moves genes 30 to 99 a lot. Treatment moves the first 20 a little."""
    r = np.random.default_rng(seed)
    arm, batch = np.arange(n) % 2, np.arange(n) // 2 % 3
    x = r.uniform(3, 9, genes) + r.normal(size=(n, genes)) * 0.7
    x[:, 30:100] += r.normal(0, 1.5, (3, 70))[batch][:, : max(0, min(genes, 100) - 30)]
    x[arm == 1, :20] += np.where(np.arange(20) % 2, 1.6, -1.6)
    table = pd.DataFrame(x, columns=[f"g{i}" for i in range(genes)])
    table.insert(0, "batch", [f"B{b + 1}" for b in batch])
    table.insert(0, "arm", np.array(["control", "treated"])[arm])
    table.insert(0, "sample", [f"S{i}" for i in range(n)])
    return table, list(table.columns[3:])


def test_reads_like_the_server_does(study):
    put("a.csv", '\ufeffid, arm ,score\n1,A,2.5\n2,B,NA\n\n3,,4\n"4",A,-\n')
    table = study.read("a.csv")
    assert list(table) == ["id", "arm", "score"] and len(table) == 4
    assert table["score"].isna().sum() == 2 and table["arm"].isna().sum() == 1
    kept = study.exclude(table, table["score"].isna(), "no score")
    study.estimate("Mean", kept["score"].mean())
    study.group("A", {"arm": "A"}, 1)
    result = saved(study)
    assert result["rows"] == [
        dict(file="a.csv", read=4, used=2, excluded=[dict(reason="no score", n=2)])
    ]
    assert result["groups"] == [dict(label="A", file="a.csv", where={"arm": "A"}, n=1)]


def test_rows_are_counted_for_a_file_read_with_pandas(study):
    table, genes = cohort(genes=30)
    put("e.csv", table)
    study.pca(pd.read_csv("in/e.csv").iloc[4:], genes, by="arm")
    # Nobody said why four rows are missing, so the server's check will ask.
    assert saved(study)["rows"] == [dict(file="e.csv", read=48, used=44, excluded=[])]


def test_estimates_take_the_forms_that_models_write(study):
    put("a.csv", "x\n1\n")
    study.read("a.csv")
    study.estimate("A", 1, statistic=("t", 2.5))
    study.estimate("A", 1, statistic=dict(name="t", value=2.5))
    first, second = saved(study)["estimates"]
    assert first == second and first["statistic"] == dict(name="t", value=2.5)
    with pytest.raises(v1.Problem, match="group column"):
        study.estimate("A", 1, shuffle=[f"g{i}" for i in range(20)])


def test_a_value_that_does_not_exist_is_null(study):
    put("a.csv", "x\n1\n")
    study.read("a.csv")
    study.estimate("Nothing", float("nan"), 1, float("inf"), p=float("nan"))
    made = saved(study)["estimates"][0]
    assert (made["value"], made["low"], made["high"], made["p"]) == (None,) * 4


def test_pca_tells_batch_from_treatment(study):
    table, genes = cohort()
    table = study.read(put("e.csv", table))
    found = study.pca(table, genes, by=["arm", "batch"])
    result = saved(study)
    v = values(result)
    assert v["Largest share of one component linked to batch"] > 90
    assert v["Total variance linked to batch"] > 2 * v["Total variance linked to arm"]
    assert p_of(result, "Total variance linked to batch") == 0.001
    x = table[genes].to_numpy()
    x = (x - x.mean(0)) / x.std(0, ddof=1)
    # Against the textbook definitions.
    s = np.linalg.svd(x, compute_uv=False) ** 2
    assert v["Variance explained by PC1"] == pytest.approx(100 * s[0] / s.sum())
    means = [x[(table["batch"] == b).to_numpy()].mean(0) for b in ("B1", "B2", "B3")]
    assert v["Total variance linked to batch"] == pytest.approx(
        100 * 16 * sum((m**2).sum() for m in means) / (x**2).sum()
    )
    assert {g["label"]: g["n"] for g in result["groups"]}["batch: B2"] == 16
    assert len(found["scores"]) == 48
    names = {"pca.png", "pca_scores.csv", "pca_loadings.csv", "pca_components.csv"}
    assert {f["path"] for f in result["files"]} == names


def test_pca_can_report_each_component(study):
    table, genes = cohort()
    parts = study.pca(study.read(put("e.csv", table)), genes, by=["arm", "batch"], components=6)
    parts, v = parts["components"], values(saved(study))
    assert len(parts) == 6 and v["Variance explained by PC6"] == parts["variance_percent"][5]
    assert v["Share of PC1 linked to batch"] > 90 and v["Share of PC1 linked to arm"] < 20
    assert v["Share of PC1 linked to batch"] == parts["batch_percent"][0]
    # The same share, from the definition of an analysis of variance.
    scores = pd.read_csv("out/pca_scores.csv")
    whole = scores["PC1"].var(ddof=0) * len(scores)
    means = scores.groupby("batch")["PC1"].agg(["mean", "size"])
    assert v["Share of PC1 linked to batch"] == pytest.approx(
        100 * ((means["mean"] - scores["PC1"].mean()) ** 2 * means["size"]).sum() / whole, rel=1e-4
    )
    with pytest.raises(v1.Problem, match="1 to 20"):
        study.pca(table, genes, components=50)


def test_pca_finds_no_link_where_there_is_none():
    r = np.random.default_rng(3)
    hits = 0
    for _ in range(40):
        s = v1.Study()
        s.figure = s.csv = lambda *a, **k: v1.plt.close("all")
        t = pd.DataFrame(r.normal(size=(30, 12)), columns=[f"m{j}" for j in range(12)])
        t["arm"] = r.permutation(["a", "b"] * 15)
        s.pca(t, [f"m{j}" for j in range(12)], by="arm")
        hits += sum(e["p"] < 0.05 for e in s.estimates if e["p"] is not None)
    # 80 tests. Chance gives 4.
    assert hits <= 11


def test_blanks_are_filled_and_reported(study):
    table, genes = cohort(genes=40)
    table.loc[3, "g1"] = np.nan
    table.loc[: len(table) // 2, "g2"] = np.nan
    table["g3"] = 5.0
    study.pca(study.read(put("e.csv", table)), genes)
    notes = " ".join(saved(study)["assumptions"])
    assert "1 blank values" in notes and "left out: g2" in notes and "never vary" in notes


@pytest.mark.parametrize("method", ["tsne", "umap"])
def test_map_measures_separation_in_the_data(study, method):
    if method == "umap":
        pytest.importorskip("umap")
    r = np.random.default_rng(5)
    kind = np.repeat([0, 1, 2], [40, 30, 20])
    x = r.normal(0, 2, (3, 10))[kind] + r.normal(size=(90, 10))
    table = pd.DataFrame(x, columns=[f"m{i}" for i in range(10)])
    table["kind"], table["coin"] = np.array(["T", "B", "NK"])[kind], r.choice(["h", "t"], 90)
    study.embed(table, list(table.columns[:10]), by=["kind", "coin"], method=method)
    study.files, study.excluded = {"t.csv": 90}, {"t.csv": []}
    result = saved(study)
    v = values(result)
    assert v["Nearest neighbours with the same kind"] > 90
    assert p_of(result, "Nearest neighbours with the same kind") == 0.001
    assert p_of(result, "Nearest neighbours with the same coin") > 0.01
    assert 0.8 < v[f"Neighbourhoods kept by the {dict(umap='UMAP', tsne='t-SNE')[method]}"] <= 1


def test_a_map_of_noise_does_not_score_well():
    """Measured against every feature. Two components of noise would flatter the map."""
    table = pd.DataFrame(np.random.default_rng(8).normal(size=(120, 12))).add_prefix("m")
    s = quiet()
    s.embed(table, list(table), method="tsne")
    assert s.estimates[0]["value"] < 0.9


def groups(sizes, features=20, spread=1.6, seed=0):
    r = np.random.default_rng(seed)
    kind = np.repeat(range(len(sizes)), sizes)
    x = r.normal(0, spread, (len(sizes), features))[kind] + r.normal(size=(len(kind), features))
    return pd.DataFrame(x, columns=[f"m{i}" for i in range(features)]), kind


def quiet():
    s = v1.Study()
    s.figure = s.csv = lambda *a, **k: v1.plt.close("all")
    return s


def test_clusters_match_planted_populations():
    table, kind = groups([120, 90, 60, 30])
    table["known"] = [f"k{i}" for i in kind]
    s = quiet()
    found = s.clusters(table, s.numeric(table), by="known")
    v = {e["name"]: e["value"] for e in s.estimates}
    assert found["supported"] == 4 and v["Agreement between clusters and known"] > 0.95
    assert [g["n"] for g in s.groups][:4] == [120, 90, 60, 30]
    # A second program needs to know the scale, or one large feature decides its answer.
    measured = [e["how"] for e in s.estimates if not e["name"].startswith("Agreement between")]
    assert len(measured) == 3 and all("scaled to equal variance" in how for how in measured)


@pytest.mark.parametrize("shape", ["round", "correlated", "skewed"])
def test_one_population_is_not_divided(shape):
    r = np.random.default_rng(11)
    x = r.normal(size=(150, 12))
    if shape != "round":
        x = x + r.normal(size=(150, 1)) * r.uniform(0.5, 1.5, 12)
    if shape == "skewed":
        x = np.exp(0.8 * x)
    s = quiet()
    table = pd.DataFrame(x, columns=[f"m{i}" for i in range(12)])
    found = s.clusters(table, list(table))
    assert found["supported"] == 1 and found["labels"] is None
    assert any("single population" in a for a in s.assumptions)
    assert s.groups == [dict(label="All rows", file="", where={}, n=150)]
    # A number that was asked for is still given, with a warning.
    s = quiet()
    assert set(s.clusters(table, list(table), k=3)["labels"]) == {1, 2, 3}
    assert any("were requested" in a for a in s.assumptions)


# limma 3.54.1, lmFit(y, ~ arm + batch) and eBayes, for the table made below.
LIMMA = Path(__file__).with_name("limma_reference.json")


def small_table():
    """Values from a fixed rule, so that R and Python read the same numbers."""
    rows = []
    for i in range(12):
        row = dict(arm="treated" if i % 2 else "control", batch=f"B{i // 4 + 1}")
        for g in range(30):
            wave = np.sin(1.7 * i + 2.3 * g) + 0.5 * np.cos(0.9 * i * (g + 1))
            size = 0.3 + (g % 7) / 5
            row[f"g{g}"] = round(
                6 + size * wave + (1.5 if i % 2 and g < 4 else 0) + (i // 4) * 0.2, 4
            )
        rows.append(row)
    return pd.DataFrame(rows)


def test_differences_match_limma():
    table = small_table()
    s = quiet()
    out = s.differential(
        table, [f"g{i}" for i in range(30)], "arm", "treated", "control", adjust="batch"
    )
    known = pd.DataFrame(json.loads(LIMMA.read_text())["genes"]).set_index("feature")
    out = out.set_index("feature").loc[known.index]
    for column in known:
        assert np.allclose(out[column], known[column], rtol=1e-6), column


def test_differences_find_planted_genes():
    table, genes = cohort()
    s = quiet()
    out = s.differential(table, genes, "arm", "treated", "control", adjust=["batch"])
    hits = set(out[out["adjusted_p"] < 0.05]["feature"])
    assert set(genes[:20]) <= hits and len(hits) <= 23
    assert s.estimates[0]["value"] == len(hits)
    assert (out.set_index("feature").loc["g1", "difference"] > 1) and s.estimates[0]["shuffle"] == [
        "arm"
    ]


def test_shuffled_labels_rarely_give_a_difference():
    table, genes = cohort(genes=60)
    r = np.random.default_rng(2)
    hits = 0
    for _ in range(60):
        s = quiet()
        s.differential(
            table.assign(arm=r.permutation(table["arm"])),
            genes,
            "arm",
            "treated",
            "control",
            "batch",
        )
        hits += s.estimates[0]["value"] > 0
    assert hits <= 8


@pytest.mark.parametrize(
    "change, message",
    [
        (
            lambda t: t.assign(batch=t["arm"].map({"control": "B1", "treated": "B2"})),
            "can't be separated",
        ),
        (lambda t: t.assign(arm="control"), "0 rows with 'treated'"),
        (lambda t: t.assign(**{c: (t[c] * 100).round() for c in t.columns[3:]}), "raw counts"),
    ],
)
def test_differences_refuse_what_cannot_be_answered(change, message):
    table, genes = cohort(genes=30)
    with pytest.raises(v1.Problem, match=message):
        quiet().differential(change(table), genes, "arm", "treated", "control", adjust="batch")


def test_turned_table_joins_its_sample_sheet(study):
    table, genes = cohort(genes=25)
    wide = table[genes].T
    wide.columns = table["sample"]
    put("genes.csv", wide.rename_axis("gene").reset_index())
    put("sheet.csv", table[["sample", "arm", "batch"]].iloc[::-1])
    rows, sheet = study.read("genes.csv"), study.read("sheet.csv")
    joined = study.join(study.turn(rows, "gene"), sheet, on="sample")
    assert list(joined["arm"]) == list(table["arm"])
    assert np.allclose(joined[genes], table[genes])
    study.pca(joined, genes, by="batch")
    result = saved(study)
    assert [r["read"] for r in result["rows"]] == [25, 48]
    assert result["groups"][0]["file"] == "sheet.csv"
    with pytest.raises(v1.Problem, match="only one table"):
        study.join(study.turn(rows, "gene"), sheet.iloc[1:], on="sample")


def test_heatmap_shows_the_most_variable(study):
    table, genes = cohort(genes=120)
    picked = study.heatmap(study.read(put("e.csv", table)), genes, by=["arm", "batch"], most=15)
    result = saved(study)
    top = table[genes].var().sort_values(ascending=False).index[:15]
    assert set(picked["feature"]) == set(top)
    assert (Path("out") / "heatmap.png").stat().st_size > 10_000
    assert result["estimates"][0]["unit"] == "%"
