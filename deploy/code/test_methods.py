"""Solvio's tested methods against planted answers and published reference values.

uv run --locked --with "numpy,pandas<3,scipy,scikit-learn,seaborn,statsmodels,umap-learn" \
  python -m pytest -q deploy/code/test_methods.py

Use the pandas version of the image, because pandas 3 reads some numbers in another way.
The tests of sequencing counts also need R with edgeR and DESeq2, as in the analysis image.
"""

import gzip
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
stats = pytest.importorskip("scipy.stats")
pytest.importorskip("sklearn")
pytest.importorskip("seaborn")

FOLDER = Path(__file__).resolve().parents[2] / "solvio" / "methods"


def version(number):
    """Load a version as a program would. Later ones import the ones before them."""
    name = f"solvio_v{number}"
    spec = importlib.util.spec_from_file_location(name, FOLDER / f"v{number}.py")
    sys.modules[name] = module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v1, v2, v3, v4, v5 = map(version, range(1, 6))


@pytest.fixture(params=[v1, v2, v3, v4, v5], ids=["v1", "v2", "v3", "v4", "v5"])
def study(request, tmp_path, monkeypatch):
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    return request.param.Study()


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


def quiet(module=v1):
    s = module.Study()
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


# Counting clusters by the gaps between them, from version 3

CELLS = {
    "CD4 T": (430, [2.6, 2.4, -0.6, -0.9, -0.9, -0.9, -0.8, -0.6, 0.6, 1.2, -0.7, -0.8]),
    "CD8 T": (300, [2.5, -0.6, 2.6, -0.9, -0.9, -0.9, -0.5, -0.3, 0.9, 0.3, -0.4, -0.7]),
    "monocyte": (260, [-0.8, 0.1, -0.9, -0.8, -0.9, 2.7, -0.2, -0.8, -0.6, -0.7, 1.7, 2.1]),
    "B": (220, [-0.8, -0.8, -0.8, 2.5, 2.4, -0.9, -0.8, -0.9, 1.3, 0.6, 1.8, -0.3]),
    "NK": (190, [-0.7, -0.8, -0.1, -0.9, -0.9, -0.8, 1.7, 2.4, 1.2, -0.7, -0.6, 0.0]),
    "dendritic": (110, [-0.9, -0.1, -0.9, -0.7, -0.8, -0.6, -0.7, -0.7, 0.0, -0.1, 3.0, 2.6]),
}
PROTEINS = "CD3 CD4 CD8 CD19 CD20 CD14 CD16 CD56 CD45RA CCR7 HLA-DR CD11c".split()


def cells(seed=84):
    """Populations that are either on or off for each protein, and close together in pairs."""
    r = np.random.default_rng(seed)
    x = np.vstack([r.normal(m, 0.5, (n, 12)) for n, m in CELLS.values()])
    table = pd.DataFrame(x, columns=PROTEINS)
    table.insert(0, "cell", [f"c{i}" for i in range(len(x))])
    table.insert(1, "donor", r.choice(["D1", "D2", "D3"], len(x)))
    table["type"] = np.repeat(list(CELLS), [n for n, _ in CELLS.values()])
    return table.sample(frac=1, random_state=seed).reset_index(drop=True)


@pytest.mark.parametrize("seed", [84, 85])
def test_neighbouring_populations_are_told_apart(seed):
    """Version 2 found 7 to 15 of these six, and the average silhouette width finds 4."""
    table = cells(seed)
    s = quiet(v3)
    found = s.clusters(table, PROTEINS, by="type")
    v = {e["name"]: e for e in s.estimates}
    assert found["supported"] == 6 and v["Number of clusters supported"]["p"] < 0.001
    assert v["Agreement between clusters and type"]["value"] > 0.99
    sizes = [g for g in s.groups if g["label"].startswith("Cluster")]
    assert [g["n"] for g in sizes] == pytest.approx([430, 300, 260, 220, 190, 110], abs=2)
    # Each cluster says what marks it.
    assert sizes[0]["label"].startswith("Cluster 1: high CD4, C") and "CD3" in sizes[0]["label"]
    assert "high CD14, CD11c, HLA-DR" in sizes[2]["label"]
    first = found["markers"][found["markers"].cluster == 5].feature
    assert set(first[:2]) == {"CD56", "CD16"} and len(first) == 12
    # The definition reaches a second program. It must hold no result and fit the contract.
    assert all(len(e["how"]) <= 500 and "6" not in e["how"] for e in s.estimates)


def shape(name, r):
    if name == "gradient":
        return r.uniform(-3, 3, (500, 1)) * r.normal(size=(1, 15)) + r.normal(size=(500, 15))
    if name == "arc":
        t = r.uniform(0, np.pi, (500, 1))
        arc = np.hstack([np.cos(t), np.sin(t)]) * 3
        return arc @ r.normal(size=(2, 10)) + r.normal(size=(500, 10)) / 2
    if name == "tails":
        return r.standard_t(3, size=(300, 10))
    if name == "skewed":
        return np.exp(0.8 * (r.normal(size=(300, 12)) + r.normal(size=(300, 1))))
    if name == "answers":
        return np.clip(np.round(r.normal(2, 1, (300, 12)) + r.normal(size=(300, 1))), 0, 4)
    return r.normal(size=(40, 500))


@pytest.mark.parametrize("name", ["gradient", "arc", "tails", "skewed", "answers", "wide"])
def test_a_continuum_is_not_divided(name):
    """Version 2 cuts the first two into 2 to 8 clusters."""
    for seed in (1, 2):
        table = pd.DataFrame(shape(name, np.random.default_rng(seed))).add_prefix("m")
        s = quiet(v3)
        found = s.clusters(table, list(table))
        assert found["supported"] == 1 and set(found["labels"]) == {1} and found["p"] >= 0.05
        assert s.groups == [dict(label="All rows", file="", where={}, n=len(table))]
        assert found["markers"].empty


def test_groups_of_samples_and_groups_in_a_large_table_are_found():
    table, kind = groups([12] * 4, features=300, spread=1.0, seed=3)
    assert quiet(v3).clusters(table, list(table))["supported"] == 4
    # Beyond 2,000 rows the number comes from a sample, and the others join the nearest cluster.
    table, kind = groups([1500, 900, 400], features=8, spread=2, seed=3)
    s = quiet(v3)
    found = s.clusters(table, list(table))
    assert found["supported"] == 3 and len(found["labels"]) == 2800
    assert [g["n"] for g in s.groups] == pytest.approx([1500, 900, 400], abs=10)
    assert any("2,000 rows chosen at random" in a for a in s.assumptions)


def test_a_number_that_was_asked_for_is_given_with_what_the_data_support():
    table, _ = groups([80, 80, 80])
    s = quiet(v3)
    found = s.clusters(table, list(table), k=2)
    assert set(found["labels"]) == {1, 2} and found["supported"] == 3
    assert "The 2 clusters were requested. The data support 3." in s.assumptions


@pytest.fixture
def third(tmp_path, monkeypatch):
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    return v3.Study()


def test_clusters_can_color_a_map_but_not_be_tested_by_it(third):
    s = third
    table = s.read(put("cells.csv", cells().drop(columns="type")))
    table["cluster"] = s.clusters(table, PROTEINS)["labels"]
    s.embed(table, PROTEINS, by=["cluster", "donor"], method="tsne")
    result = saved(s)
    names = {e["name"]: e for e in result["estimates"]}
    assert "Nearest neighbours with the same cluster" not in names
    assert names["Nearest neighbours with the same donor"]["shuffle"] == ["donor"]
    assert not [g for g in result["groups"] if g["label"].startswith("cluster:")]
    assert {"cluster_markers.csv", "cluster_markers.png", "tsne.png"} <= {
        f["path"] for f in result["files"]
    }


def test_a_map_is_still_drawn_when_there_is_one_cluster(third):
    """A program colors its map by cluster before it knows how many there are."""
    s = third
    r = np.random.default_rng(1)
    made = pd.DataFrame(r.normal(size=(120, 8))).add_prefix("m")
    for table in (s.read(put("one.csv", made)), made):
        table["cluster"] = s.clusters(table, list(made)[:8])["labels"]
        assert set(table["cluster"]) == {1}
        s.pca(table, list(made)[:8], by=["cluster"])
        s.embed(table, list(made)[:8], by=["cluster"], method="tsne")
        s.heatmap(table, list(made)[:8], by=["cluster"])
    assert saved(s)["groups"][0]["n"] == 120


def test_each_cluster_against_the_rest_has_its_own_names_and_files(third):
    """The runs that led to version 3 named the column made here as one to shuffle."""
    s = third
    table = s.read(put("cells.csv", cells().drop(columns="type")))
    labels = s.clusters(table, PROTEINS)["labels"]
    for i in (1, 2):
        table["is_population"] = np.where(labels == i, "yes", "no")
        s.differential(table, PROTEINS, "is_population", high="yes", low="no")
    result = saved(s)
    names = [e["name"] for e in result["estimates"]]
    assert len(set(names)) == len(names)
    assert "CD4, cluster 1 minus the other clusters" in names
    shown = next(e for e in result["estimates"] if e["name"].startswith("Features that differ"))
    assert shown["name"].endswith("cluster 1 minus the other clusters")
    assert "overstate the evidence" in shown["how"] and shown["shuffle"] == []
    paths = [f["path"] for f in result["files"]]
    assert "volcano-2.png" in paths and len(set(paths)) == len(paths)


def test_a_column_made_from_the_file_is_shuffled_by_its_source(third):
    s = third
    table, genes = cohort()
    table["age"] = np.random.default_rng(4).integers(30, 80, len(table))
    d = s.read(put("trial.csv", table))
    d["treated"] = d["arm"] == "treated"
    d["older"] = np.where(d["age"] > 55, "over 55", "to 55")
    d["mix"] = d["arm"] + d["batch"]
    d["coin"] = np.where(np.arange(len(d)) % 5 < 2, "h", "t")
    s.pca(d, genes, by=["treated", "older", "mix", "coin"])
    found = {e["name"].rpartition(" ")[2]: e["shuffle"] for e in s.estimates if e["p"] is not None}
    # A column made from several, or from none, has nothing in the file to stand in for it.
    assert found == {"treated": ["arm"], "older": ["age"], "mix": [], "coin": []}
    s.differential(d, genes, "treated", high=True, low=False)
    assert s.estimates[-1]["shuffle"] in ([], ["arm"])
    assert next(e for e in s.estimates if e["name"].startswith("Features"))["shuffle"] == ["arm"]


def tissues(seed=3, each=40):
    """Three tissues that clusters find exactly, in two sites."""
    r = np.random.default_rng(seed)
    kind = np.repeat([0, 1, 2], each)
    x = r.normal(size=(len(kind), 12))
    for i in range(3):
        x[kind == i, 4 * i : 4 * i + 4] += 6
    made = pd.DataFrame(x).add_prefix("m")
    made.insert(0, "site", r.choice(["north", "south"], len(kind)))
    made.insert(0, "Type", np.array(["liver", "lung", "skin"])[kind])
    return made.sample(frac=1, random_state=seed, ignore_index=True), list(made.columns[2:])


def shuffles(study):
    return {e["name"]: e["shuffle"] for e in study.estimates}


@pytest.mark.parametrize("reader", ["study", "pandas"])
def test_a_genuine_group_that_matches_the_clusters_keeps_its_results(third, reader):
    s = third
    made, x = tissues()
    name = put("cells.csv", made)
    d = s.read(name) if reader == "study" else pd.read_csv(Path("in") / name)
    assert s.clusters(d, x)["supported"] == 3
    # The file's own column, the same one renamed, and a coarser group made from it.
    s.pca(d, x, by=["Type", "site"])
    assert any(n.endswith("Type") for n in shuffles(s))
    d = d.rename(columns={"Type": "tissue"})
    d["trunk"] = np.where(d["tissue"] == "liver", "trunk", "limb")
    s.pca(d, x, by=["tissue", "trunk"])
    for column, wanted in (("tissue", ["Type"]), ("trunk", [])):
        assert {tuple(v) for n, v in shuffles(s).items() if n.endswith(" " + column)} == {
            tuple(wanted)
        }
    assert {"tissue: liver", "trunk: limb"} <= {g["label"] for g in s.groups}
    s.differential(d, x, "tissue", "liver", "lung")
    said = next(e for e in s.estimates if e["name"].startswith("Features that differ"))
    assert "cluster" not in said["name"] and "overstate" not in said["how"]


def test_named_clusters_keep_the_researchers_words(third):
    s = third
    made, x = tissues()
    d = s.read(put("cells.csv", made.drop(columns="Type")))
    labels = s.clusters(d, x)["labels"]
    d["cell"] = pd.Series(labels).map({1: "T cells", 2: "B cells", 3: "B cells"})
    s.differential(d, x, "cell", "T cells", "B cells")
    assert any(
        n.endswith("T cells (cluster 1) minus B cells (clusters 2 and 3)") for n in shuffles(s)
    )


def test_an_unrelated_column_of_numbers_is_not_the_source(third):
    """A running number in a file sorted by group separates any two groups."""
    s = third
    table, genes = cohort(n=24, genes=40)
    table = table.sort_values("arm", kind="stable", ignore_index=True)
    table["sample"] = [f"{a[:3]}_{i:02}" for i, a in enumerate(table.pop("arm"))]
    table.insert(0, "id", range(1, 25))
    table.insert(0, "code", np.r_[111:123, 211:223])
    d = s.read(put("trial.csv", table))
    d["group"] = d["sample"].str.split("_").str[0]
    s.differential(d, genes, "group", "tre", "con")
    assert set(map(tuple, shuffles(s).values())) == {()}
    # The same number in another order still says nothing, and neither does chance.
    r = np.random.default_rng(0)
    values = pd.Series(["a"] * 3 + ["b"] * 3)
    assert not v3.follows(values, pd.Series([2.5, 1.5, 3.5, 9.5, 7.5, 8.5]))
    ages = pd.Series(r.permutation(np.linspace(20, 80, 40)))
    assert v3.follows(pd.Series(np.where(ages > 55, "old", "young")), ages, tests=20)


def test_each_comparison_uses_the_clusters_that_its_column_holds(third):
    s = third
    made, x = tissues()
    d = s.read(put("cells.csv", made.drop(columns="Type")))
    d["cluster"] = s.clusters(d, x)["labels"]
    s.clusters(d[d["cluster"] == 1], x)
    s.clusters(d, x, k=2)
    before = len(s.estimates)
    for a, b in ((1, 2), (3, 2), (1, 3)):
        s.differential(d, x, "cluster", a, b)
        said = [e["name"] for e in s.estimates[before:]]
        ends = f"cluster {a} minus cluster {b}", f"in cluster {a} than in cluster {b}"
        assert said and all(n.endswith(ends) for n in said), said
        before = len(s.estimates)


def test_a_programs_own_estimate_is_kept(third):
    s = third
    made, x = tissues()
    d = s.read(put("cells.csv", made.drop(columns="Type")))
    d["cluster"] = s.clusters(d, x)["labels"]
    s.pca(d, x, by=["cluster"])
    s.estimate("Difference in age", 3.2, -1, 7.4, p=0.1, null=0, shuffle=["cluster"])
    s.group("First cluster", {"cluster": 1}, 40)
    assert shuffles(s)["Difference in age"] == []
    assert dict(label="First cluster", file="", where={}, n=40) in s.groups


@pytest.mark.parametrize("groups", [1, 3])
def test_clusters_can_replace_a_column_of_the_file(third, groups):
    s = third
    made, x = tissues()
    if groups == 1:
        made[x] = np.random.default_rng(5).normal(size=(len(made), len(x)))
    made = made.drop(columns="Type")
    made["cluster"] = np.arange(len(made)) % 4
    d = s.read(put("cells.csv", made))
    d["cluster"] = s.clusters(d, x)["labels"]
    assert d["cluster"].nunique() == groups
    s.pca(d, x, by=["cluster", "site"])
    assert not [g for g in s.groups if g["where"].get("cluster")]
    assert ["cluster"] not in shuffles(s).values() and ["site"] in shuffles(s).values()


def test_features_with_few_different_values_can_be_clustered(third):
    """There can't be more clusters than different rows."""
    r = np.random.default_rng(0)
    x = np.zeros((160, 16))
    x[:80, :8] = 1
    x[80:, 8:] = 1
    marks = np.where(r.random(x.shape) < 0.02, 1 - x, x)
    assert third.clusters(pd.DataFrame(marks).add_prefix("m"), [f"m{i}" for i in range(16)])[
        "supported"
    ] in (2, 3)
    for table in (
        pd.DataFrame(r.integers(0, 2, (300, 3))),
        pd.DataFrame(r.integers(0, 2, (100, 3)).astype(bool)),
        pd.DataFrame(r.integers(1, 4, (150, 2))),
        pd.DataFrame(np.vstack([r.normal(4, 1, (150, 10)), np.zeros((60, 10))])),
    ):
        table = table.add_prefix("m")
        found = v3.Study().clusters(table, list(table))
        assert 1 <= found["supported"] <= len(table.drop_duplicates())
    assert any("only a few different values" in t for t in third.assumptions)


def test_features_that_rise_together_leave_one_component(third):
    r = np.random.default_rng(0)
    a = np.r_[r.normal(0, 1, 60), r.normal(8, 1, 60)]
    assert third.clusters(pd.DataFrame(dict(a=a, b=2 * a + 1)), ["a", "b"])["supported"] == 2
    assert "clusters.png" in {f["path"] for f in saved(third)["files"]}


def test_agreement_does_not_depend_on_the_order_of_the_rows(third):
    r = np.random.default_rng(1)
    x = r.normal(size=(5600, 6))
    x[5000:] += 5
    table = pd.DataFrame(x).add_prefix("m")
    third.clusters(table, list(table), k=2)
    agreed = next(e for e in third.estimates if e["name"].startswith("Agreement when"))
    assert agreed["value"] > 0.95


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


# Raw sequencing counts, from version 2


def has(package):
    script = f"q(status = !requireNamespace('{package}', quietly = TRUE))"
    return (
        bool(shutil.which("Rscript")) and not subprocess.run(["Rscript", "-e", script]).returncode
    )


needs = {
    "edger": pytest.mark.skipif(not has("edgeR"), reason="edgeR is not installed"),
    "deseq2": pytest.mark.skipif(not has("DESeq2"), reason="DESeq2 is not installed"),
}
needs["voom"] = needs["edger"]
each = pytest.mark.parametrize("method", [pytest.param(m, marks=k) for m, k in needs.items()])


@pytest.fixture(params=[v2, v3, v4, v5], ids=["v2", "v3", "v4", "v5"])
def second(request, tmp_path, monkeypatch):
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    return request.param.Study()


def libraries(seed=3, n=12, genes=2000, changed=200, depth=(0.4, 2.5)):
    """Negative binomial counts. Batch moves every gene, and treatment the first ones."""
    r = np.random.default_rng(seed)
    arm, batch = np.arange(n) % 2, np.arange(n) // 2 % 2
    typical = np.exp(r.normal(4.2, 1.6, genes))
    typical[:changed] = np.exp(r.normal(5.5, 0.8, changed))
    effect = np.where(np.arange(genes) < changed, 1.5 * np.where(np.arange(genes) % 2, 1, -1), 0)
    moved = r.normal(0, 0.4, (2, genes))
    size = np.exp(r.uniform(*np.log(depth), n))
    mean = typical * 2 ** (effect * arm[:, None] + moved[batch]) * size[:, None]
    spread = 0.08 + 1 / typical
    table = pd.DataFrame(
        r.negative_binomial(1 / spread, 1 / (1 + spread * mean)),
        columns=[f"g{i}" for i in range(genes)],
    )
    table.insert(0, "batch", [f"B{b + 1}" for b in batch])
    table.insert(0, "arm", np.array(["control", "treated"])[arm])
    table.insert(0, "sample", [f"S{i}" for i in range(n)])
    return table, list(table.columns[3:]), effect


COMPARE = dict(group="arm", high="treated", low="control", adjust=["batch"])


@each
def test_counts_finds_the_planted_genes(second, method):
    put("counts.csv", libraries()[0])
    d = second.read("counts.csv")
    _, x, effect = libraries()
    found = second.counts(d, x, **COMPARE, method=method).set_index("gene")
    result = saved(second)
    hits = found.index[found["adjusted_p"] < 0.05]
    planted = {f"g{i}" for i in np.flatnonzero(effect)}
    assert len(planted & set(hits)) > 0.9 * len(planted)
    assert len(set(hits) - planted) < 0.12 * len(hits)
    truth = pd.Series(effect, index=x)[list(planted)]
    assert np.corrcoef(truth, found["log2_fold_change"].reindex(truth.index).fillna(0))[0, 1] > 0.95
    counted = values(result)
    total = counted["Genes that differ at a 5% false discovery rate"]
    assert total == len(hits) == counted["Higher in treated"] + counted["Lower in treated"]
    # Intervals and p-values come from one test, so they say the same.
    inside = (found["low"] < 0) & (found["high"] > 0)
    assert (inside == (found["p"] > 0.05)).mean() > 0.995
    overall = p_of(result, "Genes that differ at a 5% false discovery rate")
    # Even shuffled labels give DESeq2 a gene or two, so this would not be a fair test.
    assert overall is None if method == "deseq2" else overall < 1e-6
    top = result["estimates"][3]
    assert top["name"].endswith("log2 fold change, treated minus control") and top["p"] < 1e-6
    assert result["estimates"][0]["shuffle"] == ["arm"]
    assert {f["path"] for f in result["files"]} == {"genes.csv", "volcano.png"}
    assert [g["n"] for g in result["groups"]] == [6, 6]


@each
def test_counts_finds_nothing_without_an_effect(second, method):
    found = []
    for seed in (5, 6, 7):
        d, x, _ = libraries(seed, changed=0)
        table = second.counts(d, x, **COMPARE, method=method)
        found.append(int((table["adjusted_p"] < 0.05).sum()))
        assert 0.02 < (table["p"] < 0.05).mean() < 0.09
    assert max(found) <= 3


# The same analysis as its users write it, with labels, factors and a formula.
USUAL = """
suppressPackageStartupMessages(library(PACKAGE)); d <- read.csv("t.csv")
k <- t(as.matrix(d[, -(1:3)])); d$arm <- factor(d$arm, c("control", "treated")); d$batch <- factor(d$batch)
"""
USUALLY = {
    "edger": """x <- model.matrix(~batch + arm, d); y <- DGEList(k); y <- y[filterByExpr(y, x), , keep.lib.sizes = FALSE]
y <- estimateDisp(calcNormFactors(y), x); r <- topTags(glmQLFTest(glmQLFit(y, x, robust = TRUE), coef = "armtreated"), Inf)$table
r <- data.frame(gene = rownames(r), fold = r$logFC, p = r$PValue, q = r$FDR)""",
    "voom": """x <- model.matrix(~batch + arm, d); y <- DGEList(k); y <- y[filterByExpr(y, x), , keep.lib.sizes = FALSE]
r <- topTable(eBayes(lmFit(voom(calcNormFactors(y), x), x), robust = TRUE), coef = "armtreated", number = Inf, confint = TRUE)
r <- data.frame(gene = rownames(r), fold = r$logFC, p = r$P.Value, q = r$adj.P.Val, low = r$CI.L)""",
    "deseq2": """colnames(k) <- d$sample; s <- DESeqDataSetFromMatrix(k[rowSums(k) >= 10, ], d[, 1:3], ~batch + arm)
r <- results(DESeq(s, quiet = TRUE), contrast = c("arm", "treated", "control"), alpha = 0.05)
r <- data.frame(gene = rownames(r), fold = r$log2FoldChange, p = r$pvalue, q = r$padj, low = r$log2FoldChange - qnorm(0.975) * r$lfcSE)""",
}


@each
def test_counts_gives_what_the_package_gives(second, method):
    # Sixteen samples, so that DESeq2 also replaces outliers.
    d, x, _ = libraries(8, n=16)
    d.loc[2, "g700"] = 90_000
    d.to_csv("t.csv", index=False)
    package = {"deseq2": "DESeq2"}.get(method, "edgeR")
    script = USUAL.replace("PACKAGE", package) + USUALLY[method] + '\nwrite.csv(r, "r.csv")'
    subprocess.run(["Rscript", "--vanilla", "-e", script], check=True, capture_output=True)
    usual = pd.read_csv("r.csv").set_index("gene").dropna(subset="p")
    ours = second.counts(d, x, **COMPARE, method=method).set_index("gene").loc[usual.index]
    for a, b in (("fold", "log2_fold_change"), ("p", "p"), ("q", "adjusted_p"), ("low", "low")):
        if a in usual:
            np.testing.assert_allclose(ours[b], usual[a], rtol=1e-4, atol=1e-8, equal_nan=True)


@needs["edger"]
def test_untested_genes_are_counted_as_excluded_rows(second):
    d, x, _ = libraries(4, genes=400, changed=20)
    d[x[-30:]] = 0
    genes = d.set_index("sample")[x].T.rename_axis("gene").reset_index()
    put("counts.csv", genes)
    put("samples.csv", d[["sample", "arm", "batch"]].iloc[::-1])
    turned = second.turn(second.read("counts.csv"), "gene")
    joined = second.join(turned, second.read("samples.csv"), on="sample")
    for _ in range(2):
        tested = len(second.counts(joined, x, **COMPARE))
    rows = {r["file"]: r for r in saved(second)["rows"]}
    assert tested <= 370 and rows["counts.csv"]["used"] == tested
    assert [e["n"] for e in rows["counts.csv"]["excluded"]] == [400 - tested]
    assert "too few counts" in rows["counts.csv"]["excluded"][0]["reason"]
    assert rows["samples.csv"]["used"] == 12 and not any(
        "400 genes" in n for n in second.assumptions
    )
    # A comparison that tests every remaining gene leaves none out.
    second._leave_out(x, [True] * 400)
    assert {r["file"]: r["used"] for r in saved(second)["rows"]}["counts.csv"] == 400


@needs["edger"]
def test_counts_uses_depth_that_a_log_scale_loses(second):
    d, x, effect = libraries(9, n=8, depth=(0.15, 4))
    planted = {f"g{i}" for i in np.flatnonzero(effect)}
    ours = second.counts(d, x, **COMPARE)
    logged = v1.Study.differential(second, second.log_cpm(d, x), x, **COMPARE)
    found = [len(planted & set(t.iloc[:, 0][t["adjusted_p"] < 0.05])) for t in (ours, logged)]
    assert found[0] > 1.2 * found[1]
    assert any("times the counts of the smallest" in note for note in second.assumptions)


@pytest.mark.parametrize("module", [v2, v5], ids=["v2", "v5"])
@pytest.mark.parametrize(
    "change, scale",
    [
        (lambda v: np.log2(v + 1), "log2(value + 1)"),
        (np.log10, "log10(value)"),
        (np.log1p, "ln(value + 1)"),
        (lambda v: v, ""),
        (lambda v: np.log2(v) - 3.3, ""),
    ],
)
def test_differential_names_the_scale_of_its_values(tmp_path, monkeypatch, change, scale, module):
    random = np.random.default_rng(6)
    values = np.exp(random.normal(4, 0.5, (12, 40))).round(2)
    values[6:, 0] *= 20
    names = [f"g{i}" for i in range(40)]
    d = pd.DataFrame(values, columns=names).assign(arm=["a"] * 6 + ["b"] * 6)
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    d.to_csv("in/tpm.csv", index=False)
    for said in ("", "log2, centered"):
        study = module.Study()
        d = study.read("tpm.csv")
        # Changing the table that was read must not hide how it was changed.
        d[names] = change(d[names])
        study.differential(d, names, "arm", high="b", low="a", scale=said)
        study.save()
        result = json.loads(Path("out/result.json").read_text())
        wanted = said or scale
        between = f"difference in {wanted}, " if wanted else ""
        assert result["estimates"][3]["name"] == f"g0, {between}b minus a"
        assert (f"The values compared are {wanted}." in result["method"]) == bool(wanted)


@pytest.mark.parametrize("adjust, within", [(["person"], True), (["batch"], False), ([], False)])
def test_a_paired_comparison_is_not_called_independent(tmp_path, monkeypatch, adjust, within):
    random = np.random.default_rng(4)
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    people = np.repeat([f"P{i}" for i in range(12)], 2)
    level = np.repeat(random.normal(8, 3, (12, 30)), 2, axis=0)
    values = level + random.normal(0, 0.2, (24, 30))
    values[1::2, 0] += 1
    d = pd.DataFrame(values, columns=[f"g{i}" for i in range(30)]).assign(
        person=people, tissue=["normal", "tumor"] * 12, batch=["a"] * 12 + ["b"] * 12
    )
    study = v5.Study()
    d = study.read(put("pairs.csv", d))
    found = study.differential(
        d, study.numeric(d), "tissue", high="tumor", low="normal", adjust=adjust
    )
    # Only within a person does the change show.
    assert (found["adjusted_p"].min() < 0.001) == within
    notes = " ".join(saved(study)["assumptions"])
    assert ("Samples with the same person are compared with each other." in notes) == within
    assert ("treated as independent" in notes) != within


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "latin-1"])
def test_a_compressed_table_is_read_like_a_plain_one(tmp_path, monkeypatch, encoding):
    """The worker fetches a large file as it is stored, so a program finds it compressed."""
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    monkeypatch.chdir(tmp_path)
    text = (
        " probe ,gene,dose,GSM1,GSM2,passed,site,later\n"
        "1007_s_at,MIR4640; DDR1,none,1.25,7,True,007,\n"
        '"1053, at",N/A,low,NA,8,False, 12 ,\n'
        "\n"
        "117_at,Müller,NaN,0.1,none,TRUE,-,\n"
    )
    # Words that only start after many rows.
    text += (
        "".join(f"p{i},g,low,{i / 7!r},{i},True,1,\n" for i in range(1200))
        + "z,g,low,1,2,x,3,late\n"
    )
    Path("in/plain.csv").write_text(text, encoding=encoding)
    Path("in/packed.csv.gz").write_bytes(gzip.compress(text.encode(encoding)))
    study = v5.Study()
    plain, packed = study.read("plain.csv"), study.read("packed.csv.gz")
    pd.testing.assert_frame_equal(packed, plain, check_dtype=False, check_exact=True)
    assert [pd.api.types.is_numeric_dtype(packed[c]) for c in packed] == [
        *(False, False, False, True, True, False, True, False)
    ]
    assert packed["dose"][0] == "none" and pd.isna(packed["GSM2"][2])
    # What counts rows and recognizes excluded samples knows it too.
    kept = study.exclude(packed, packed["gene"].isna(), "no gene")
    assert len(kept) == len(packed) - 1
    rows = {r["file"]: r for r in saved(study)["rows"]}
    assert rows["packed.csv.gz"]["excluded"] == [{"reason": "no gene", "n": 1}]
    assert rows["packed.csv.gz"]["read"] == rows["plain.csv"]["read"] == 1204


@pytest.mark.parametrize(
    "change, scale",
    [
        (np.log2, "log2(value)"),
        (lambda v: np.log2(v.clip(lower=1)), "log2(value)"),
        (lambda v: np.log2(v + 1), "log2(value + 1)"),
        (lambda v: np.log(v), "ln(value)"),
        (lambda v: v, ""),
    ],
)
def test_a_large_table_names_the_right_logarithm(tmp_path, monkeypatch, change, scale):
    """With one decimal, most of a million values also match the logarithm of value + 1 by chance."""
    random = np.random.default_rng(3)
    names = [f"g{i}" for i in range(9000)]
    values = np.exp(random.normal(5, 1.5, (60, 9000))).round(1) + 0.1
    (tmp_path / "in").mkdir()
    monkeypatch.chdir(tmp_path)
    pd.DataFrame(values, columns=names).to_csv("in/chips.csv", index=False)
    study = v5.Study()
    d = study.read("chips.csv")
    assert study._scaled(change(d[names]).to_numpy(dtype=float)) == scale


@pytest.mark.parametrize("order", ["after joining", "before joining", "by hand"])
def test_a_group_named_none_and_rows_left_out_in_any_order(second, order):
    d, x, _ = libraries(genes=60, changed=0, n=6)
    d = d.reset_index(drop=True)
    runs = [f"run{i}" for i in range(len(d))]
    dose = (["none", "low", "high"] * len(d))[: len(d)]
    d[x].T.set_axis(runs, axis=1).rename_axis("gene").to_csv("in/counts.csv")
    sheet = pd.DataFrame(
        dict(run_id=runs, dose=dose, score=["1", "none", *"34567890123"[: len(d) - 2]])
    )
    sheet.to_csv("in/runs.csv", index=False)
    genes, sheet = second.read("counts.csv"), second.read("runs.csv")
    assert (sheet["dose"] == "none").sum() == dose.count("none")
    # Among numbers, none is still a blank.
    assert sheet["score"].isna().sum() == 1 and pd.api.types.is_numeric_dtype(sheet["score"])
    if order == "before joining":
        sheet = second.exclude(sheet, sheet["dose"] == "low", "low dose")
        joined = second.join(second.turn(genes, "gene"), sheet, on="sample", other="run_id")
    elif order == "after joining":
        joined = second.join(second.turn(genes, "gene"), sheet, on="sample", other="run_id")
        joined = second.exclude(joined, joined["dose"] == "low", "low dose")
    else:
        sheet = second.exclude(sheet, sheet["dose"] == "low", "low dose")
        turned = genes.set_index("gene").T.reset_index().rename(columns={"index": "run_id"})
        joined = second.join(sheet, turned, on="run_id")
    assert set(joined["dose"]) == {"none", "high"} and len(joined) == len(d) - dose.count("low")
    rows = {r["file"]: r for r in saved(second)["rows"]}
    assert rows["runs.csv"]["excluded"] == [dict(reason="low dose", n=dose.count("low"))]
    assert rows["runs.csv"]["used"] == len(joined) and rows["counts.csv"]["used"] == 60


def test_the_output_says_which_methods_ran(second, capsys):
    d, x, _ = libraries(genes=60, changed=0)
    second.heatmap(second.log_cpm(d, x), x)
    saved(second)
    assert "\nTested methods that ran: heatmap\n" in capsys.readouterr().out


def test_a_patient_stays_until_the_last_visit_goes(second):
    pd.DataFrame(dict(patient=list("abc"), arm=list("xyx"))).to_csv("in/patients.csv", index=False)
    visits = pd.DataFrame(dict(visit=range(6), patient=list("aabbcc"), value=[1, 2, 3, 4, 5, 6.5]))
    visits.to_csv("in/visits.csv", index=False)
    both = second.read("visits.csv").merge(second.read("patients.csv"), on="patient")
    kept = second.exclude(both, both["visit"].isin([0, 2, 3]), "too early")
    assert list(kept["visit"]) == [1, 4, 5]
    rows = {r["file"]: r for r in saved(second)["rows"]}
    assert (rows["visits.csv"]["used"], rows["patients.csv"]["used"]) == (3, 2)


def test_excluding_nothing_is_allowed_after_joining(second):
    d = libraries(genes=60, changed=0)[0]
    assert second.exclude(d, d["arm"].isna(), "no arm").equals(d)
    with pytest.raises(v1.Problem, match="which rows of the files"):
        second.exclude(d, d["arm"] == "treated", "treated")


def test_a_table_with_genes_in_rows_is_turned_first(second):
    d, x, _ = libraries(genes=60, changed=0)
    genes = d.set_index("sample")[x].T.rename_axis("gene").reset_index()
    put("counts.csv", genes)
    put("samples.csv", d[["sample", "arm", "batch"]])
    table, sheet = second.read("counts.csv"), second.read("samples.csv")
    with pytest.raises(v1.Problem, match="Turn it first"):
        second.log_cpm(table, list(sheet["sample"]))
    right = second.log_cpm(second.turn(table, "gene"), x)
    np.testing.assert_allclose(right[x], second.log_cpm(d, x)[x])
    # Without a sample sheet, thousands of rows and a few columns give it away.
    with pytest.raises(v1.Problem, match="Turn it first"):
        v2.Study().log_cpm(pd.concat([genes] * 20), list(genes.columns[1:]))


def test_counts_refuses_what_it_cannot_test(second):
    d, x, _ = libraries(genes=60, changed=0)
    logged = second.log_cpm(d, x)
    for table, options, said in (
        (logged, {}, "not raw counts"),
        (logged.assign(**{f: 2 ** logged[f] for f in x}), {}, "not raw counts"),
        (logged.assign(**{x[0]: -1.0}), {}, "can't be blank or negative"),
        (d.assign(batch=d["arm"]), {}, "can't be separated"),
        (d, dict(high="placebo"), "0 samples with 'placebo'"),
        (d, dict(adjust=["site"]), "no column named 'site'"),
        (d, dict(method="ttest"), "edger, voom, deseq2"),
        (d.assign(**{f: d[f].where(d["sample"] != "S3", 0) for f in x}), {}, "1 samples have no"),
    ):
        with pytest.raises(v1.Problem, match=said):
            second.counts(table, x, **{**COMPARE, **options})
    with pytest.raises(v1.Problem, match="Use counts"):
        second.differential(d, x, **COMPARE)
    with pytest.raises(v1.Problem, match="no counts"):
        second.log_cpm(d.assign(**{f: 0 for f in x}), x)


GENES = [f"ENSG{i:011d}" for i in range(1, 1001)]


@pytest.fixture
def annotation(tmp_path, monkeypatch):
    """A small copy of the two annotation databases. Set 1 holds the first 40 genes."""
    folder = tmp_path / "library"
    made = {}
    for package, name in (("org.Hs.eg.db", "org.Hs.eg.sqlite"), ("GO.db", "GO.sqlite")):
        (folder / package / "extdata").mkdir(parents=True)
        made[package] = sqlite3.connect(folder / package / "extdata" / name)
    human, terms = made.values()
    human.executescript(
        "CREATE TABLE ensembl (_id, ensembl_id); CREATE TABLE genes (_id, gene_id);"
        "CREATE TABLE gene_info (_id, symbol); CREATE TABLE go_bp_all (_id, go_id, evidence);"
    )
    terms.execute("CREATE TABLE go_term (go_id, term)")
    random = np.random.default_rng(1)
    for i, g in enumerate(GENES, 1):
        human.execute("INSERT INTO ensembl VALUES (?, ?)", (i, g))
        human.execute("INSERT INTO genes VALUES (?, ?)", (i, str(i)))
        human.execute("INSERT INTO gene_info VALUES (?, ?)", (i, f"SYM{i}"))
    sets = {"GO:1": range(1, 41), "GO:all": range(1, 901), "GO:tiny": range(1, 6)}
    sets |= {f"GO:r{s}": random.choice(np.arange(1, 901), 60, replace=False) for s in range(30)}
    for term, members in sets.items():
        terms.execute("INSERT INTO go_term VALUES (?, ?)", (term, f"process {term[3:]}"))
        # Two kinds of evidence for one gene count once.
        rows = [(int(i), term, e) for i in members for e in ("IEA", "IDA")]
        human.executemany("INSERT INTO go_bp_all VALUES (?, ?, ?)", rows)
    for database in made.values():
        database.commit()
    monkeypatch.setattr(v2, "ANNOTATION", folder)


@pytest.mark.parametrize("kind", ["ensembl", "versions", "symbols", "entrez"])
def test_enriched_finds_the_planted_set(second, annotation, kind):
    write = {
        "ensembl": lambda i: GENES[i],
        "versions": lambda i: f"{GENES[i]}.7",
        "symbols": lambda i: f"SYM{i + 1}",
        "entrez": lambda i: float(i + 1),
    }[kind]
    listed = [*range(30), *range(400, 420), 950]
    found = second.enriched(
        [write(i) for i in listed], [write(i) for i in range(1000)], name="Higher", shuffle=["arm"]
    )
    # 900 tested genes have a set, and 50 listed ones do. All 900 and the five are out of range.
    top = found.iloc[0]
    assert top["name"] == "process 1" and len(found) == 31
    assert (top["tested_genes"], top["listed_genes"]) == (40, 30)
    assert top["fold_enrichment"] == pytest.approx((30 / 50) / (40 / 900))
    exact = stats.fisher_exact([[30, 20], [10, 840]], alternative="greater").pvalue
    assert top["p"] == pytest.approx(exact)
    result = saved(second)
    first = result["estimates"][0]
    assert first["name"] == (
        "Higher, number of enriched biological processes at a 5% false discovery rate"
    )
    assert first["value"] == 1 and first["shuffle"] == ["arm"] and first["p"] < 1e-20
    assert result["estimates"][1]["name"] == "Higher, fold enrichment, process 1"
    assert {f["path"] for f in result["files"]} == {"enriched.csv", "enriched.png"}
    if kind != "entrez":
        assert "SYM1;" in top["genes"]


def test_enriched_reports_none_without_genes_and_takes_your_own_sets(second, annotation):
    second.enriched([], GENES)
    none = saved(second)["estimates"]
    assert [(e["value"], e["p"]) for e in none] == [(0, 1)]
    own = pd.DataFrame(dict(pathway=["A"] * 20 + ["B"] * 20, gene=[f"m{i}" for i in range(40)]))
    found = second.enriched([f"m{i}" for i in range(12)], [f"m{i}" for i in range(200)], sets=own)
    assert list(found["set"]) == ["A", "B"] and found["adjusted_p"][0] < 0.001
    # Genes in none of your sets are still part of the background.
    assert found["fold_enrichment"][0] == pytest.approx((12 / 12) / (20 / 200))
    result = saved(second)
    assert "The background is every tested gene (200)" in result["method"]
    assert "which is every tested gene." in result["estimates"][-1]["how"]


def test_enriched_refuses_a_wrong_background(second, annotation):
    for genes, background, options, said in (
        (["ENSG9"], GENES, {}, "not in the background"),
        (GENES[:5], GENES[:50], {}, "every gene that was tested"),
        (GENES[:600], GENES, {}, "most of the tested genes"),
        (["Actb"], ["Actb", *(f"Mm{i}" for i in range(200))], {}, "known human genes"),
        (GENES[:5], GENES, dict(sets="KEGG"), "BP, MF, CC"),
        (GENES[:5], GENES, dict(sets=pd.DataFrame(dict(a=[1]))), "two columns"),
    ):
        with pytest.raises(v1.Problem, match=said):
            second.enriched(genes, background, **options)


def test_counts_names_human_genes(second, annotation, monkeypatch):
    n = len(GENES)
    found = pd.DataFrame(dict(mean=5.0, fold=np.linspace(-3, 3, n), statistic=np.linspace(-9, 9, n),
                              df=20.0, p=np.linspace(1e-9, 1, n), adjusted_p=np.linspace(1e-6, 1, n)))  # fmt: skip
    monkeypatch.setattr(v2.Study, "_r", staticmethod(lambda *a: found))
    d, x, _ = libraries(genes=n, changed=0)
    d = d.rename(columns=dict(zip(x, GENES, strict=True)))
    table = second.counts(d, GENES, **COMPARE)
    assert table["symbol"][0] == "SYM1" and table["gene"][0] == GENES[0]
    top = saved(second)["estimates"][3]["name"]
    assert top == f"SYM1 ({GENES[0]}), log2 fold change, treated minus control"


@pytest.mark.skipif(not v2.ANNOTATION.is_dir(), reason="needs the annotation of the image")
def test_enriched_knows_the_interferon_response(second):
    listed = "ISG15 MX1 MX2 OAS1 OAS2 OAS3 IFIT1 IFIT2 IFIT3 STAT1 STAT2 IRF7 IFI6 RSAD2".split()
    human = v2.Study._database("org.Hs.eg.db", "org.Hs.eg.sqlite")
    tested = [
        r[0]
        for r in human.execute("SELECT DISTINCT symbol FROM gene_info JOIN go_bp_all USING (_id)")
    ]
    found = second.enriched(listed, tested)
    assert any("interferon" in name or "virus" in name for name in found["name"][:5])
    assert found["adjusted_p"][0] < 1e-10


def test_an_older_image_says_what_to_do_instead(second, monkeypatch):
    monkeypatch.setattr(v2, "ANNOTATION", Path("nowhere"))
    with pytest.raises(v1.Problem, match="is older and has no gene annotation"):
        second.enriched(GENES[:9], GENES)
    d, x, _ = libraries(genes=60, changed=0)

    def run(stderr):
        return lambda *a, **k: subprocess.CompletedProcess(a, 1, "", stderr)

    monkeypatch.setattr(subprocess, "run", run("there is no package called ‘edgeR’"))
    with pytest.raises(v1.Problem, match="is older and has no edgeR. Use log_cpm"):
        second.counts(d, x, **COMPARE)
    monkeypatch.setattr(subprocess, "run", run("Error: something else"))
    with pytest.raises(v1.Problem, match="edgeR stopped. Error: something else"):
        second.counts(d, x, **COMPARE)


def test_enriched_says_how_many_listed_genes_it_could_test(third, annotation):
    # One listed gene has no annotation, so 50 of the 51 are tested.
    third.enriched([GENES[i] for i in [*range(30), *range(400, 420), 950]], GENES, name="Higher")
    third.enriched([GENES[i] for i in range(100, 130)], GENES, name="Lower")
    result = saved(third)
    assert "Higher: Over-representation" in result["method"]
    assert "among the 50 annotated genes of 51 listed, with" in result["method"]
    assert "30 of the 50 annotated genes of 51 listed." in result["estimates"][1]["how"]
    # All 30 of the other list are annotated.
    assert "Lower: Over-representation" in result["method"]
    assert "among 30 listed genes, with" in result["method"]
