"""Single-cell files as the worker's reader and the tested methods see them, on made-up data.

They need packages that only the analysis image has:

uv run --with pyarrow --with anndata --with matplotlib --with statsmodels --with scikit-learn \
  python -m pytest -q tests/test_single_cell_files.py
"""

import json
import sys
from pathlib import Path

import pytest

from solvio import large_tables
from solvio.code_contract import Result, check_groups
from solvio.large_tables import Unreadable

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
sparse = pytest.importorskip("scipy.sparse")
h5py = pytest.importorskip("h5py")
anndata = pytest.importorskip("anndata")
for needed in ("pyarrow", "matplotlib", "statsmodels", "sklearn", "seaborn"):
    pytest.importorskip(needed)

DONORS, CELLS, GENES = 10, 60, 300


def made(seed=1, donors=DONORS):
    """Two groups of people. G5 is higher in the patients' B cells, and B cells are fewer there."""
    random = np.random.default_rng(seed)
    level = random.gamma(2, 1.5, GENES)
    rows, counts = [], []
    for i in range(donors):
        ill = i % 2 == 0
        own = level * random.lognormal(0, 0.15, GENES)
        for _ in range(CELLS):
            kind = "B cell" if random.random() < (0.3 if ill else 0.6) else "T cell"
            mean = own.copy()
            if ill and kind == "B cell":
                mean[5] *= 6
            counts.append(random.poisson(mean * random.lognormal(0, 0.2)))
            rows.append(
                dict(donor_id=f"P{i}", disease="asthma" if ill else "normal", cell_type=kind,
                     age=30 + i, leiden=str(int(random.integers(0, 3))), score=random.random())
            )  # fmt: skip
    obs = pd.DataFrame(rows, index=[f"cell{i}" for i in range(len(rows))])
    for column in ("donor_id", "disease", "cell_type", "leiden"):
        obs[column] = obs[column].astype("category")
    var = pd.DataFrame(
        dict(feature_name=[f"G{i}" for i in range(GENES)]),
        index=[f"ENSG{i:011d}" for i in range(GENES)],
    )
    return obs, var, np.array(counts, dtype="float32")


def logged(counts):
    return np.log1p(1e4 * counts / counts.sum(axis=1, keepdims=True)).astype("float32")


def written(folder, name="lung.h5ad", shape="csr", **data):
    obs, var, counts = data.pop("data", None) or made()
    turn = dict(csr=sparse.csr_matrix, csc=sparse.csc_matrix, dense=np.asarray)[shape]
    where = data.pop("where", "raw")
    a = anndata.AnnData(turn(logged(counts)), obs=obs, var=var)
    if where == "raw":
        a.raw = anndata.AnnData(turn(counts), obs=obs, var=var)
    elif where == "layer":
        a.layers["counts"] = turn(counts)
    elif where == "X":
        a.X = turn(counts)
    a.obsm["X_umap"] = np.random.default_rng(0).normal(size=(len(obs), 2))
    a.uns["rank_genes_groups"] = dict(params=dict(method="wilcoxon"))
    folder.mkdir(exist_ok=True)
    a.write_h5ad(folder / name, compression="gzip")
    return folder / name


@pytest.mark.parametrize("shape", ["csr", "csc", "dense"])
@pytest.mark.parametrize("where", ["raw", "layer", "X"])
def test_a_file_is_described_without_its_people(shape, where, tmp_path):
    path = written(tmp_path, shape=shape, where=where)
    found = large_tables.describe(path, "lung.h5ad")
    about = found["cells"]
    assert found["rows"] == DONORS * CELLS and about["genes"] == GENES
    assert about["counts"] == dict(raw="raw/X", layer="layers/counts", X="X")[where]
    assert about["patient"] == "donor_id" and about["patients"] == DONORS
    assert set(about["of_patient"]) == {"disease", "age"}
    assert about["symbols"] == "feature_name" and about["maps"] == ["X_umap"]
    assert about["results"] == ["rank_genes_groups"]
    assert set(about["labels"]) == {"disease", "cell_type", "leiden"}
    assert about["labels"]["disease"] == [["asthma", 300, 5], ["normal", 300, 5]]
    assert "P0" not in json.dumps(found) and "cell0" not in json.dumps(found)
    kinds = {c["name"]: c["type"] for c in found["columns"]}
    assert kinds["age"] == kinds["score"] == "number" and kinds["donor_id"] == "text"


def test_a_file_without_people_or_counts(tmp_path):
    obs, var, counts = made()
    obs = obs.drop(columns=["donor_id", "age"])
    path = written(tmp_path, data=(obs, var.set_index("feature_name"), counts), where="")
    about = large_tables.describe(path, "a.h5ad")["cells"]
    assert about["patient"] == "" and about["patients"] == 0 and about["of_patient"] == []
    assert about["counts"] == "" and about["symbols"] == ""
    assert [m["kind"] for m in about["matrices"]] == ["log-normalized"]
    assert about["labels"]["disease"] == [["asthma", 300, 0], ["normal", 300, 0]]


def test_people_by_other_names(tmp_path):
    for i, name in enumerate(("Patient_ID", "subject", "orig.ident", "sampleName", "mouse.id")):
        obs, var, counts = made(donors=4)
        path = written(
            tmp_path, f"{i}.h5ad", data=(obs.rename(columns=dict(donor_id=name)), var, counts)
        )
        assert large_tables.describe(path, "a.h5ad")["cells"]["patient"] == name


def older(path):
    """The format before AnnData 0.7, with a table as one array and labels as numbers."""
    obs, var, counts = made(donors=4)
    kinds = [("index", "S10"), ("cell_type", "i1"), ("donor", "S4")]
    labels = zip(obs.index, obs["cell_type"].cat.codes, obs["donor_id"], strict=True)
    with h5py.File(path, "w") as f:
        f["obs"] = np.array([(i.encode(), k, d.encode()) for i, k, d in labels], dtype=kinds)
        f["var"] = np.array([(g.encode(),) for g in var["feature_name"]], dtype=[("index", "S10")])
        f["uns/cell_type_categories"] = np.array(["B cell", "T cell"], dtype="S10")
        f["X"] = counts
    return path


def test_a_file_from_an_older_version(tmp_path):
    found = large_tables.describe(older(tmp_path / "old.h5ad"), "old.h5ad")
    assert found["rows"] == 240 and found["cells"]["counts"] == "X"
    assert found["cells"]["patient"] == "donor" and found["cells"]["patients"] == 4
    assert {k for k, *_ in found["cells"]["labels"]["cell_type"]} == {"B cell", "T cell"}


def test_the_methods_read_an_older_file(study):
    path = older(Path("in") / "old.h5ad")
    s = study.Study()
    c = s.cells("old.h5ad")
    assert set(c["cell_type"]) == {"B cell", "T cell"} and s.genes["old.h5ad"][5] == "G5"
    d, x = s.per_donor(c, "donor", by="cell_type")
    assert d[x].to_numpy().sum() == h5py.File(path)["X"][:].sum()


def test_other_files_are_refused(tmp_path):
    good = written(tmp_path / "good").read_bytes()
    bad = tmp_path / "bad.h5ad"
    for data, why in (
        (b"", "can read"),
        (b"not a file" * 100, "can read"),
        (good[:9000], "end of"),
    ):
        bad.write_bytes(data)
        with pytest.raises(Unreadable, match=why):
            large_tables.describe(bad, "bad.h5ad")
    with h5py.File(bad, "w") as f:
        f["matrix"] = np.zeros(3)
    with pytest.raises(Unreadable, match="can read"):
        large_tables.describe(bad, "bad.h5ad")


def test_the_reader_describes_and_counts_like_a_table(tmp_path, monkeypatch):
    path = written(tmp_path / "files")
    monkeypatch.chdir(tmp_path)
    for f in ("in", "out"):
        Path(f).mkdir()
    large_tables.describe_all(dict(abc=["lung.h5ad", str(path)], bad=["bad.h5ad", "in/none"]))
    found = json.loads(Path("out/files.json").read_text())
    assert found["abc"]["rows"] == 600 and "plain" not in found["abc"]
    assert "can read" in found["bad"]["unreadable"]
    obs = anndata.read_h5ad(path).obs
    ill = obs[(obs["disease"] == "asthma") & (obs["cell_type"] == "B cell")]
    sizes = ill.groupby("donor_id", observed=True).size()
    groups = [
        dict(label="a", where={"disease": "asthma", "cell_type": "B cell"}, n=len(ill)),
        dict(label="b", where={"disease": "asthma", "cell_type": "B cell"}, each="donor_id", n=5),
        dict(label="c", where={"cell_type": "B cell", "disease": "asthma"}, each="donor_id",
             least=int(sizes.max()), n=1),
        dict(label="d", where={}, each="donor_id", n=10),
        dict(label="e", where={"leiden": "1"}, n=1),
    ]  # fmt: skip
    Path("out/result.json").write_text(
        json.dumps(dict(status="answered", rows=[], estimates=[], groups=groups))
    )
    large_tables.count_groups({"lung.h5ad": str(path)})
    counted = json.loads(Path("out/solvio_counts.json").read_text())["lung.h5ad"]
    assert [c["exact"] for c in counted] == [
        len(ill), 5, int((sizes == sizes.max()).sum()), 10, int((obs["leiden"] == "1").sum()),
    ]  # fmt: skip


# The tested methods


@pytest.fixture
def study(tmp_path, monkeypatch):
    folder = Path(__file__).resolve().parents[1] / "solvio/methods"
    for v in range(1, 6):
        (tmp_path / f"solvio_v{v}.py").write_bytes((folder / f"v{v}.py").read_bytes())
        sys.modules.pop(f"solvio_v{v}", None)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    import solvio_v4

    return solvio_v4


def result():
    data = json.loads(Path("out/result.json").read_text())
    return data, Result.model_validate(data)


@pytest.mark.parametrize("shape", ["csr", "csc", "dense"])
@pytest.mark.parametrize("where", ["raw", "layer", "X"])
def test_counts_are_added_up_for_each_person(shape, where, study, monkeypatch):
    monkeypatch.setattr(study, "PIECE", 7_001)
    data = made()
    written(Path("in"), shape=shape, where=where, data=data)
    s = study.Study()
    c = s.cells("lung.h5ad")
    d, x = s.per_donor(c, "donor_id", by="cell_type", keep=["disease"], least=1)
    obs, _, counts = data
    keys = [obs["donor_id"].astype(str), obs["cell_type"].astype(str)]
    truth = pd.DataFrame(counts, index=obs.index).groupby(keys).sum()
    assert len(d) == len(truth) == 20
    mine = d.set_index(["donor_id", "cell_type"])[x].loc[truth.index]
    assert np.allclose(mine.to_numpy(), truth.to_numpy()[:, [int(g[4:]) for g in x]])
    assert (d.groupby("donor_id")["disease"].nunique() == 1).all()


def test_a_planted_effect_is_found_in_its_cell_type(study, monkeypatch):
    written(Path("in"))
    s = study.Study()
    c = s.read("lung.h5ad")
    c = s.exclude(c, c["leiden"] == "2", "doublets")
    gone = int((s.source_files["lung.h5ad"]["leiden"] == "2").sum())
    d, x = s.per_donor(c, "donor_id", by="cell_type", keep=["disease"], least=5)

    def fold(method, values, design, fdr):
        size = values.sum(axis=1, keepdims=True)
        y = np.log2(1e4 * values / size + 0.5)
        a, b = y[design[:, 1] == 1], y[design[:, 1] == 0]
        change = a.mean(axis=0) - b.mean(axis=0)
        t = change / np.sqrt(1e-9 + a.var(axis=0, ddof=1) / len(a) + b.var(axis=0, ddof=1) / len(b))
        p = 2 * study.stats.t.sf(np.abs(t), 8)
        return pd.DataFrame(
            dict(
                mean=y.mean(axis=0),
                fold=change,
                statistic=t,
                df=8.0,
                p=p,
                adjusted_p=study.benjamini(p),
            )
        )

    import solvio_v2

    monkeypatch.setattr(study.Study, "_r", staticmethod(fold))
    assert list(fold(None, np.ones((4, 2)), np.array([[1, 1], [1, 1], [1, 0], [1, 0]]), 0)) == list(
        solvio_v2.FOUND
    )
    one = d[d["cell_type"] == "B cell"]
    table = s.counts(one, x, "disease", high="asthma", low="normal")
    assert table.iloc[0]["symbol"] == "G5" and 2 < table.iloc[0]["log2_fold_change"] < 3.2
    s.save()
    data, read = result()
    used = int(one["cells"].sum())
    assert data["rows"][0]["read"] == 600 and data["rows"][0]["used"] == used
    assert [e["n"] for e in data["rows"][0]["excluded"]] == [gone, 600 - gone - used]
    assert data["groups"] == [
        dict(label=f"disease: {v}, B cell", file="lung.h5ad", n=5, each="donor_id", least=5,
             where=dict(cell_type="B cell", disease=v))
        for v in ("asthma", "normal")
    ]  # fmt: skip
    assert "G5 (ENSG00000000005), log2 fold change, asthma minus normal, B cell" in [
        e.name for e in read.estimates
    ]


def test_rows_of_one_person_are_not_compared_as_two(study):
    written(Path("in"))
    s = study.Study()
    c = s.cells("lung.h5ad")
    d, x = s.per_donor(c, "donor_id", by="cell_type", keep=["disease"])
    with pytest.raises(study.Problem, match="several rows"):
        s.counts(d, x, "disease", high="asthma", low="normal")
    with pytest.raises(study.Problem, match="No donor_id has 1000"):
        s.per_donor(c, "donor_id", least=1000)
    with pytest.raises(study.Problem, match="no column named"):
        s.per_donor(c, "patient")


def test_a_label_that_differs_within_people_gives_a_row_for_each_value(study):
    obs, var, counts = made(donors=4)
    obs["visit"] = pd.Categorical(np.where(np.arange(len(obs)) % 2, "before", "after"))
    written(Path("in"), data=(obs, var, counts))
    s = study.Study()
    d, x = s.per_donor(s.cells("lung.h5ad"), "donor_id", keep=["visit", "disease"])
    assert len(d) == 8 and set(d["visit"]) == {"before", "after"}
    assert any("Put donor_id in adjust" in n for n in s.assumptions)


def test_shares_of_cell_types(study):
    written(Path("in"))
    s = study.Study()
    c = s.cells("lung.h5ad", maps=["X_umap"])
    assert {"X_umap_1", "X_umap_2"} <= set(c)
    table = s.composition(c, "donor_id", "cell_type", "disease", high="asthma", low="normal")
    s.save()
    data, read = result()
    b = next(e for e in read.estimates if e.name.startswith("Share of B cell"))
    truth = table.groupby("disease")["B cell"].mean()
    assert b.value == pytest.approx(truth["asthma"] - truth["normal"]) and -45 < b.value < -15
    assert b.p < 0.01 and b.low < b.value < b.high
    assert [(g.each, g.n) for g in read.groups] == [("donor_id", 5)] * 2
    assert data["rows"][0]["used"] == 600 and Path("out/shares.png").stat().st_size > 5000


def test_expression_of_named_genes(study):
    data = made()
    written(Path("in"), data=data)
    s = study.Study()
    c = s.cells("lung.h5ad")
    e = s.expression(c[c["cell_type"] == "B cell"], ["g5", "ENSG00000000007"])
    truth = logged(data[2])[:, [5, 7]][(data[0]["cell_type"] == "B cell").to_numpy()]
    assert np.allclose(e[["g5", "ENSG00000000007"]].to_numpy(), truth, atol=1e-4)
    with pytest.raises(study.Problem, match="not in lung.h5ad: NOPE"):
        s.expression(c, ["NOPE"])


def test_a_file_without_counts_offers_means(study):
    data = made()
    written(Path("in"), data=data, where="")
    s = study.Study()
    c = s.cells("lung.h5ad")
    with pytest.raises(study.Problem, match="mean=True"):
        s.per_donor(c, "donor_id")
    d, x = s.per_donor(c[c["cell_type"] == "B cell"], "donor_id", keep=["disease"], mean=True)
    s.differential(d, x, "disease", high="asthma", low="normal", scale="log-normalized")
    s.save()
    _, read = result()
    top = next(e for e in read.estimates if "ENSG" in e.name or e.name.startswith("G"))
    assert "G5" in top.name or "ENSG00000000005" in top.name
    assert [(g.each, g.n) for g in read.groups] == [("donor_id", 5)] * 2


def test_added_controls_are_not_genes(study):
    obs, var, counts = made()
    var["feature_name"] = [
        f"ERCC-{i:05d} (spike-in control)" if i >= GENES - 4 else f"G{i}" for i in range(GENES)
    ]
    written(Path("in"), data=(obs, var, counts))
    s = study.Study()
    _, x = s.per_donor(s.cells("lung.h5ad"), "donor_id")
    assert x == list(var.index[:-4])
    assert any("4 added controls (ERCC) aren't genes" in note for note in s.assumptions)


def test_a_table_that_was_numbered_again_is_refused(study):
    """Its rows would point to the counts of other cells."""
    data = made()
    written(Path("in"), data=data)
    s = study.Study()
    c = s.cells("lung.h5ad")
    some = c[c["cell_type"] == "B cell"].sort_values("score")
    d, x = s.per_donor(some, "donor_id")
    mine = (data[0]["cell_type"] == "B cell").to_numpy()
    donors = data[0]["donor_id"].to_numpy()
    sums = [data[2][mine & (donors == name)].sum(axis=0) for name in d["donor_id"]]
    assert np.allclose(d[x].to_numpy(), sums)
    ages = pd.DataFrame(dict(donor_id=[f"P{i}" for i in range(DONORS)], bmi=range(DONORS)))
    for other in (
        some.reset_index(drop=True),
        some.merge(ages, on="donor_id"),
        some.set_index("leiden"),
        pd.concat([some, some]),
    ):
        other.attrs["file"] = "lung.h5ad"
        for use in (
            lambda t: s.per_donor(t, "donor_id"),
            lambda t: s.composition(t, "donor_id", "cell_type", "disease", "asthma", "normal"),
            lambda t: s.expression(t, ["G5"]),
        ):
            with pytest.raises(study.Problem, match="numbered again"):
                use(other)
    # A new column doesn't change the rows.
    c["old"] = c["donor_id"].map(lambda name: int(name[1:]) > 4)
    assert len(s.per_donor(c[c["old"]], "donor_id")[0]) == 5


def test_a_column_named_twice_is_kept_once(study):
    written(Path("in"))
    s = study.Study()
    c = s.cells("lung.h5ad")
    d, _ = s.per_donor(c, "donor_id", by="cell_type", keep=["cell_type", "disease"])
    assert list(d).count("cell_type") == 1 and len(d) == 2 * DONORS
    assert not any("differs between the cells" in n for n in s.assumptions)


def test_a_table_of_ones_own_cannot_leave_out_cells(study):
    data = made()
    written(Path("in"), data=data)
    s = study.Study()
    own = data[0].reset_index(drop=True)
    with pytest.raises(study.Problem, match="on a table from read or cells"):
        s.exclude(own, own["leiden"] == "2", "doublets")


def test_a_donor_with_too_few_cells_leaves_a_confirmed_group(study):
    import solvio_v5

    obs, var, counts = made()
    # Only 5 cells of the first patient are left.
    first = np.flatnonzero((obs["donor_id"] == "P0").to_numpy())
    kept = np.setdiff1d(np.arange(len(obs)), first[5:])
    written(Path("in"), data=(obs.iloc[kept].reset_index(drop=True), var, counts[kept]))
    people = obs.groupby("donor_id", observed=True)["disease"].first().astype(str)
    groups = people.map({"asthma": "ill", "normal": "healthy"}).rename("group").reset_index()
    groups.insert(0, "sample", groups["donor_id"])
    groups.to_csv("in/groups.csv", index=False)
    s = solvio_v5.Study()
    c = s.cells("lung.h5ad")
    c["group"] = c["donor_id"].astype(str).map(people.map({"asthma": "ill", "normal": "healthy"}))
    d, x = s.per_donor(c, "donor_id", keep=["group"], least=10, mean=True)
    s.differential(d, x, "group", high="ill", low="healthy")
    # The program may report them again.
    s.group("ill", {"group": "ill"}, 4, file="groups.csv", each="donor_id", least=10)
    s.save()
    _, read = result()
    assert [(g.file, g.where, g.each, g.least, g.n) for g in read.groups] == [
        ("groups.csv", {"group": "ill"}, "donor_id", 10, 4),
        ("groups.csv", {"group": "healthy"}, "donor_id", 10, 5),
    ]
    contents = {"groups.csv": Path("in/groups.csv").read_bytes()}
    assert check_groups(read, contents, {"lung.h5ad": []}) == []
    # More donors than the researcher confirmed, or no single-cell file that could explain it.
    read.groups[0].n = 6
    assert "has 5 different values" in check_groups(read, contents, {"lung.h5ad": []})[0]
    assert "no row of groups.csv" in check_groups(read, contents)[0]


@pytest.mark.parametrize("samples", [1, 2])
@pytest.mark.parametrize("read_it", [True, False])
def test_confirmed_donors_can_be_compared_within_cell_types(study, read_it, samples):
    import solvio_v5

    data = made()
    written(Path("in"), data=data)
    people = data[0].groupby("donor_id", observed=True)["disease"].first().astype(str)
    named = people.map({"asthma": "ill", "normal": "healthy"})
    pd.DataFrame(
        {"sample": f"{d} | S{n}", "group": named[d], "person": d, "donor_id": d}
        for d in named.index
        for n in range(samples)
    ).to_csv("in/groups.csv", index=False)
    s = solvio_v5.Study()
    listed = s.read("groups.csv") if read_it else pd.read_csv("in/groups.csv")
    c = s.cells("lung.h5ad")
    of = listed.drop_duplicates("donor_id").set_index("donor_id")["group"]
    c["group"] = c["donor_id"].astype(str).map(of)
    d, x = s.per_donor(c, "donor_id", by="cell_type", keep=["group"], least=10, mean=True)
    for kind in ("B cell", "T cell"):
        one = d[d["cell_type"] == kind]
        s.differential(one, x, "group", high="ill", low="healthy")
    s.save()
    _, read = result()
    assert {(g.label, g.file, g.each, g.least) for g in read.groups} == {
        (f"{name}, {kind}", "groups.csv", "donor_id", 10)
        for name in ("ill", "healthy")
        for kind in ("B cell", "T cell")
    }
    contents = {"groups.csv": Path("in/groups.csv").read_bytes()}
    assert check_groups(read, contents, {"lung.h5ad": []}) == []
    read.groups[0].n = 7
    assert "has 7" in check_groups(read, contents, {"lung.h5ad": []})[0]


def test_large_plain_values_are_not_taken_for_logarithms(study):
    import solvio_v5

    plain = np.array([320.5, 410.25, 900.0])
    for undo in solvio_v5.LOGS.values():
        assert solvio_v5.Study._found(undo, plain, np.array([1.0, 2.0, 3.0])) == 0


def test_one_donor_in_both_groups_is_no_dead_end(study):
    import solvio_v5

    obs, var, counts = made()
    written(Path("in"), data=(obs, var, counts))
    s = solvio_v5.Study()
    c = s.cells("lung.h5ad")
    c["polyp"] = np.where(c["disease"] == "asthma", "serrated", "adenoma")
    own = np.flatnonzero((c["donor_id"] == "P1").to_numpy())
    c.iloc[own[:30], c.columns.get_loc("polyp")] = "serrated"
    sides = dict(high="serrated", low="adenoma")
    d, x = s.per_donor(c, "donor_id", by="polyp", least=10, mean=True)
    # The model of each person would drop the nine others.
    table = s.differential(d, x, "polyp", **sides, adjust=["donor_id"])
    s.save()
    _, read = result()
    assert [g.n for g in read.groups] == [6, 5]
    assert any("1 of 10 donor_id is in both groups" in a for a in read.assumptions)
    means = d.groupby("polyp")[x[5]].mean()
    row = table[(table == x[5]).any(axis=1)].iloc[0]
    assert row["difference"] == pytest.approx(means["serrated"] - means["adenoma"], rel=1e-4)
    # With more of them, the comparison has to be within people.
    for i in (3, 5):
        own = np.flatnonzero((c["donor_id"] == f"P{i}").to_numpy())
        c.iloc[own[:30], c.columns.get_loc("polyp")] = "serrated"
    d, x = s.per_donor(c, "donor_id", by="polyp", least=10, mean=True)
    with pytest.raises(solvio_v5.Problem, match="put donor_id in adjust"):
        s.differential(d, x, "polyp", **sides)
    plain = pd.DataFrame(d.to_numpy(), columns=d.columns).rename(columns={"donor_id": "person"})
    with pytest.raises(solvio_v5.Problem, match="Only 3 of 10 people have several rows"):
        s.differential(plain.infer_objects(), x, "polyp", **sides, adjust=["person"])


def test_shares_can_be_adjusted_for_what_describes_a_donor(study):
    import statsmodels.formula.api as smf

    obs, var, counts = made(donors=16)
    number = obs["donor_id"].str[1:].astype(int)
    obs["sex"] = pd.Categorical(np.where(number % 3 == 0, "female", "male"))
    obs["age"] = (40 + number * 7 % 23).astype(float)
    written(Path("in"), data=(obs, var, counts))
    s = study.Study()
    c = s.cells("lung.h5ad")
    sides = dict(high="asthma", low="normal")
    s.composition(c, "donor_id", "cell_type", "disease", **sides)
    s.composition(c, "donor_id", "cell_type", "disease", **sides, adjust=["sex", "age"])
    s.save()
    _, read = result()
    plain, adjusted = (
        next(e for e in read.estimates if e.name == f"Share of B cell, asthma minus normal{more}")
        for more in ("", ", adjusted for sex and age")
    )
    people = obs.groupby("donor_id", observed=True).agg(
        ill=("disease", "first"), sex=("sex", "first"), age=("age", "first"),
        share=("cell_type", lambda v: 100 * (v == "B cell").mean()),
    )  # fmt: skip
    people["ill"] = (people["ill"] == "asthma").astype(float)
    fit = smf.ols("share ~ ill + sex + age", people.astype({"sex": str}))
    truth = fit.fit(cov_type="HC3", use_t=True)
    assert adjusted.value == pytest.approx(truth.params["ill"], rel=1e-4)
    assert [adjusted.low, adjusted.high] == pytest.approx(
        list(truth.conf_int().loc["ill"]), rel=1e-4
    )
    assert plain.value == pytest.approx(
        people.groupby("ill")["share"].mean().diff().iloc[-1], rel=1e-4
    )
    assert {f.path for f in read.files} == {"shares.png", "shares.csv", "shares_adjusted.csv"}
    assert [(g.each, g.n) for g in read.groups] == [("donor_id", 8)] * 2
    assert "robust standard errors (HC3)" in read.method


def test_shares_are_not_adjusted_for_a_label_of_cells_or_of_one_donor(study):
    obs, var, counts = made()
    obs["site"] = pd.Categorical(np.where(obs["donor_id"] == "P3", "north", "south"))
    written(Path("in"), data=(obs, var, counts))
    s = study.Study()
    c = s.cells("lung.h5ad")
    asked = ("donor_id", "cell_type", "disease", "asthma", "normal")
    with pytest.raises(study.Problem, match="leiden differs between the cells of one donor_id"):
        s.composition(c, *asked, adjust="leiden")
    with pytest.raises(study.Problem, match="belongs to one donor_id only"):
        s.composition(c, *asked, adjust="site")


def test_the_limit_for_certainty_is_the_p_value_of_a_huge_t():
    from scipy import stats

    from solvio.code_cells import least_p

    for donors in (4, 12, 34, 200):
        exact = np.log(2) + stats.t.logsf(100, donors - 2)
        assert least_p(donors) == pytest.approx(exact, rel=0.02)


def test_ages_written_as_text_are_not_used_as_groups(study):
    """Each label takes a term of the model, so most donors would drop out of the comparison."""
    obs, var, counts = made(donors=16)
    age = 40 + obs["donor_id"].str[1:].astype(int) * 7 % 23
    obs["stage"] = pd.Categorical(age.astype(str) + "-year-old stage")
    written(Path("in"), data=(obs, var, counts))
    s = study.Study()
    c = s.cells("lung.h5ad")
    d, x = s.per_donor(c, "donor_id", keep=["disease", "stage"], least=1)
    sides = dict(high="asthma", low="normal")
    asked = r"stage has 1\d different labels in 16 rows.*make that a column first"
    with pytest.raises(study.Problem, match=asked):
        s.counts(d, x, "disease", **sides, adjust=["stage"])
    with pytest.raises(study.Problem, match=asked):
        s.composition(c, "donor_id", "cell_type", "disease", **sides, adjust=["stage"])
    d["age"] = d["stage"].astype(str).str.extract(r"(\d+)")[0].astype(float)
    assert s._design(d, "disease", "asthma", "normal", ["age"])[2].shape == (16, 3)


def test_a_number_stays_a_number_in_a_small_study(study):
    table = pd.DataFrame(
        dict(arm=["a", "b"] * 3, age=[41.0, 45, 52, 58, 63, 60], batch=[1, 1, 2, 2, 3, 3])
    )
    s = study.Study()
    assert s._design(table, "arm", "a", "b", ["age"])[2].shape == (6, 3)
    assert s._design(table, "arm", "a", "b", ["batch"])[2].shape == (6, 4)
    # A pair is two rows with one ID. One person without a partner is left out, and the note says so.
    pairs = pd.DataFrame(dict(arm=["a", "b"] * 4 + ["a"], who=[f"P{i // 2}" for i in range(9)]))
    s._design(pairs, "arm", "a", "b", ["who"])
    assert any("1 rows are the only one with their value of who" in n for n in s.assumptions)
