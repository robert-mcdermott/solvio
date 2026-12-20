from solvio import finding_checks, pathway_review, terminology


def comparison(shared=3, mixed=0, passing=(True, False)):
    return dict(
        topics=[dict(label="R-HSA-6809371 · Formation of the cornified envelope")],
        comparisons=[dict(shared=shared, mixed=mixed, passing=passing)],
    )


def test_equivalent_phrases_bind_claim_and_passage_without_broadening_to_gene_mentions():
    name = "Formation of the cornified envelope"
    assert '"cornified envelope formation"' in terminology.expand([name])[0]
    assert terminology.expand(["regulation of " + name]) == ["regulation of " + name]
    assert pathway_review.phrase("Keratinization").search("Keratinisation was assessed.")
    assert not pathway_review.phrase("Keratinization").search("keratin marker")
    assert not pathway_review.phrase("Keratinization").search("hyperkeratinization")
    claim = name + " was upregulated."
    good = "Cornified-envelope formation was upregulated."
    other = "One cornified envelope gene was upregulated."
    ref = dict(kind="pathway", observation=dict(label=name), cohortReport=comparison())
    checks = [dict(claim=claim, quote=p, verdict="support") for p in (good, other)]
    finding_checks.verify(ref, checks)
    assert [c["verdict"] for c in checks] == ["support", "unclear"]
    assert "attribution" in checks[1]["interpretationChecks"][0]
    assert not pathway_review.phrase(name).search(
        "Cornified envelope proteins and formation of tissue."
    )


def test_conflicting_directions_require_distinct_sources_and_matching_checked_words():
    def evidence(n, word):
        claim = f"Cornified envelope formation was {word}."
        return (claim, n, dict(key=f"PMID {n}", doi="duplicate"), [[claim]])

    up = evidence(1, "upregulated")
    down = evidence(2, "downregulated")
    (row,) = pathway_review.reconcile(comparison(), [up, down, up])
    assert row["refs"] == [1, 2]
    assert "Only some cohorts" in row["text"]
    assert "both upregulation and downregulation" in row["text"]
    assert "overlapping evidence" in row["text"]
    assert "cornified envelope formation" in row["text"]
    for other in [
        evidence(1, "downregulated"),
        evidence(2, "not downregulated"),
        (*down[:3], [[up[0]]]),
        (*down[:3], [[down[0]], ["A related gene was measured."]]),
    ]:
        (row,) = pathway_review.reconcile(comparison(), [up, other])
        assert "both upregulation and downregulation" not in row["text"]


def test_mixed_and_disjoint_sets_distinguished_even_when_all_pass():
    for brief, expected in [
        (comparison(4, 2, (True, True)), "2 of 4"),
        (comparison(0, 0, (True, True)), "no hit spans all"),
    ]:
        (row,) = pathway_review.reconcile(brief, [])
        assert expected in row["text"] and "remains open" in row["text"]
        assert not row["refs"]


def test_matching_requires_supported_passages_in_all_saved_assessments():
    passage = "Cornified envelope formation was measured."
    source = dict(excerpt=passage)
    row = dict(claim=passage, citations=[dict(source=1, review=0)])
    check = dict(source=1, quote=passage, verdict="support")

    def read(second):
        return list(
            pathway_review.checked_links(row, [row, row], [[check], [second]], {1: 9}, [source])
        )

    assert read(check)[0][1] == 9
    assert not read(dict(check, verdict="unclear"))
    assert not read(dict(check, quote="Invented"))
    source["publicationAlerts"] = ["Correction"]
    assert not read(check)


def test_gene_description_and_pathway_assessment_cannot_form_a_contradiction():
    brief = comparison()
    brief["topics"][0]["label"] = "R-HSA-6805567 · Keratinization"
    gene = "Keratinization genes were downregulated."
    check = dict(claim="Keratinization was downregulated.", quote=gene, verdict="support")
    ref = dict(kind="pathway", observation=brief["topics"][0], cohortReport=brief)
    finding_checks.verify(ref, [check])
    assert check["verdict"] == "unclear" and not check["quote"]
    process = "Keratinisation was upregulated."
    links = [(gene, 2, {}, [[gene]]), (process, 4, {}, [[process]])]
    (row,) = pathway_review.reconcile(brief, links)
    assert row["geneRefs"] == [2] and row["refs"] == [4]
    assert "measurements may differ" in row["text"]
    assert "both upregulation" not in row["text"]
    (row,) = pathway_review.reconcile(brief, links[:1])
    assert not row["refs"] and "remains open" in row["text"]
