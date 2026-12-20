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


def test_compare_extracts_real_methods_and_leaves_background_and_negations_out():
    brief = comparison()
    claim = "Cornified envelope formation was measured."

    def link(n, text):
        return claim, n, dict(excerpt=text, key=f"PMID {n}"), [[claim]]

    a = "We enrolled 41 patients in a prospective cohort."
    b = "We studied cultured cells using RNA sequencing."
    links = [
        link(1, f"BACKGROUND: Other studies used mice. METHODS: {a} RESULTS: {claim}"),
        link(2, f"{b} {claim}"),
        link(3, f"We did not include patients. {claim}"),
    ]
    (row,) = pathway_review.reconcile(brief, links, compare=True)
    first, second, unknown = row["methods"]
    assert first["quotes"] == [a] and second["quotes"] == [b]
    assert first["design"] == ["cohort", "prospective"]
    assert second["population"] == ["cultured cells"]
    assert unknown == dict(ref=3, quotes=[], population=[], design=[])
    assert "different terms" in row["comparison"] and "designs or assays" in row["comparison"]


def test_revision_uses_new_checked_records_only_and_preserves_global_numbers():
    claim = "Cornified envelope formation was upregulated."
    name = "Formation of the cornified envelope"
    gap = dict(
        topic=name, terms=["cornified envelope", "skin"], target="context", reason="Few leads"
    )
    searches = [dict(citations=[1]), dict(pathwayFollowup=gap, citations=[1, 2])]
    original = dict(key="PMID 20", doi="common", excerpt="Other paper.")
    paper = dict(key="PMID 21", excerpt="We studied skin. " + claim)

    def check(source, claim=claim):
        info = pathway_review.followup_scope(searches, [original, source], {1: 7, 2: 11})
        (item,) = pathway_review.reconcile(
            comparison(), [(claim, 11, source, [[claim]])], followup=info
        )
        return item["revision"]

    assert "added 1 checked process reference" in check(paper)
    for altered in (dict(paper, doi="common"), dict(paper, excerpt=claim)):
        assert "No distinct new" in check(altered)
    assert "No distinct new" in check(paper, "Cornified envelope genes were elevated.")
    assert "genes or markers only" in check(
        paper, "Cornified envelope formation genes were elevated."
    )
    searches[-1].update(citations=[1])
    assert "No additional records" in check(paper)
    searches[-1].update(failure="timeout")
    assert "failed" in check(paper)


def test_new_checked_direction_changes_interpretation_only_with_matching_passages():
    name = "Formation of the cornified envelope"
    gap = dict(topic=name, terms=[name, "skin", "cohort"], target="cohort", reason="Few leads")
    searches = [dict(citations=[1]), dict(pathwayFollowup=gap, citations=[2])]
    up = name + " was upregulated."
    down = name + " was downregulated."
    sources = [
        dict(key=f"PMID {i}", excerpt="We analyzed skin. " + text)
        for i, text in enumerate([up, down], 1)
    ]
    scope = pathway_review.followup_scope(searches, sources, {1: 10, 2: 20})

    def check(claim):
        links = [(up, 10, sources[0], [[up]]), (claim, 20, sources[1], [[down]])]
        (item,) = pathway_review.reconcile(comparison(), links, followup=scope)
        return item["revision"]

    assert "challenges the earlier direction" in check(down)
    assert "remains unverified" in check(up)
