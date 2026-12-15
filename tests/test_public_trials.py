import json
from io import StringIO

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio.cohort_reviews import digest
from solvio.management import public_trials as public


def run(*args):
    out = StringIO()
    call_command("benchmark_public_trials", "--json", *args, stdout=out)
    return json.loads(out.getvalue())


@pytest.fixture
def example(tmp_path, monkeypatch):
    abstract = "The primary outcome was sleep at week 8. We enrolled 40 people. NCT99000123."
    endpoint = {"measure": "Hours of sleep at night", "timeFrame": "Week 8"}
    case = {
        "pmid": "424242",
        "nct": "NCT99000123",
        "updated": "2025-01-01",
        "sha256": digest(["PMID 424242", abstract, "NCT99000123", "2025-01-01", [endpoint], 1]),
        "primary": 1,
        "window": 1,
        "claims": [
            [2, "The team enrolled 40 people.", "support"],
            [2, "The team enrolled 50 people.", "flag"],
            ["registry", "The protocol changed its primary outcome.", "flag"],
        ],
    }
    path = tmp_path / "example.json"
    path.write_text(json.dumps([case]))
    monkeypatch.setattr(public, "FIXTURE", path)
    monkeypatch.setattr(public, "CACHE", tmp_path / "cache")
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "www.ebi.ac.uk":
            assert request.url.params["query"] == "EXT_ID:424242 AND SRC:MED"
            return httpx.Response(
                200,
                json={
                    "resultList": {
                        "result": [
                            {
                                "pmid": "424242",
                                "source": "MED",
                                "title": "Study",
                                "abstractText": abstract,
                            }
                        ]
                    }
                },
            )
        assert str(request.url) == "https://clinicaltrials.gov/api/v2/studies/NCT99000123"
        return httpx.Response(
            200,
            json={
                "protocolSection": {
                    "identificationModule": {"nctId": "NCT99000123", "briefTitle": "Example"},
                    "statusModule": {"lastUpdatePostDateStruct": {"date": "2025-01-01"}},
                    "outcomesModule": {"primaryOutcomes": [endpoint]},
                    "contactsLocationsModule": {"contact": "exclude me"},
                }
            },
        )

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    return requests


def test_verified_cache_offline_default_and_pinned_pair(example):
    with pytest.raises(CommandError, match="--fetch"):
        run()
    assert not example
    report = run("--fetch")
    assert len(example) == 2
    assert run("--fetch") == run() == report
    assert len(example) == 2
    assert report["reference"] == "development labels"
    assert report["summary"]["linked"]["hits"] == 1
    assert report["summary"]["missed"] == {"hits": 0, "total": 2, "rate": 0}
    assert report["summary"]["falseAlarms"]["hits"] == 0
    assert "sleep" not in json.dumps(report)
    (cache,) = public.CACHE.glob("*.json")
    assert "exclude me" not in cache.read_text()
    cache.write_text(cache.read_text().replace("week 8", "week 7"))
    with pytest.raises(CommandError, match="Evidence changed"):
        run()


def test_missing_link_cannot_pass_empty_suggestion(example, monkeypatch):
    monkeypatch.setattr(public.evidence, "trial_link", lambda papers: (None, "No match"))
    data = json.loads(public.FIXTURE.read_bytes())
    data[0]["primary"] = 0
    public.FIXTURE.write_text(json.dumps(data))
    summary = run("--fetch")["summary"]
    assert all(summary[field]["hits"] == 0 for field in ("linked", "primary", "window"))


def form(tmp_path, template, code, **changes):
    path = tmp_path / (code + ".json")
    answers = dict(primary=1, window=1, claim1="support", claim2="flag", claim3="flag")
    path.write_text(
        json.dumps({**template, "reviewer": code, "answers": {"424242": answers | changes}})
    )
    return str(path)


def test_agreed_judgments_replace_seed_labels_and_exclude_skips(example, tmp_path):
    template = run("--fetch", "--packet")
    assert not any(template["answers"]["424242"].values())
    assert "predicted" not in json.dumps(template) and "correct" not in json.dumps(template)
    a = form(tmp_path, template, "alpha", claim1="flag", claim2="support", window="skip")
    b = form(tmp_path, template, "beta", claim1="flag", claim2="support", primary=0)
    report = run("--reviews", a, b)
    assert report["reference"] == "reviewer agreement"
    assert report["summary"]["missed"] == {"hits": 1, "total": 2, "rate": 0.5}
    assert report["summary"]["falseAlarms"] == {"hits": 1, "total": 1, "rate": 1}
    assert report["summary"]["agreement"] == {"hits": 3, "total": 4, "rate": 0.75}
    assert report["summary"]["primary"]["rate"] is None
    assert report["skipped"] == [["424242", "window"]]
    assert report["disagreements"] == [["424242", "primary"]]
    assert "alpha" not in json.dumps(report)


@pytest.mark.parametrize(
    "invalid", [{"primary": True}, {"primary": 4}, {"claim2": None}, {"extra": "flag"}]
)
def test_review_requires_complete_valid_fields(example, tmp_path, invalid):
    packet = run("--fetch", "--packet")
    with pytest.raises(CommandError):
        run("--reviews", form(tmp_path, packet, "a"), form(tmp_path, packet, "b", **invalid))


def test_reject_edited_packet_or_same_reviewer(example, tmp_path):
    packet = run("--fetch", "--packet")
    a = form(tmp_path, packet, "reviewer")
    with pytest.raises(CommandError, match="distinct"):
        run("--reviews", a, a)
    packet["evidence"]["424242"]["passages"]["1"] = "Other source"
    with pytest.raises(CommandError, match="differs"):
        run("--reviews", a, form(tmp_path, packet, "other"))


def test_invalid_passage_index_does_not_use_negative_indexing(example):
    cases = json.loads(public.FIXTURE.read_bytes())
    cases[0]["claims"][0][0] = 0
    public.FIXTURE.write_text(json.dumps(cases))
    with pytest.raises(CommandError, match="Invalid claim passage"):
        run("--fetch")


def test_shipped_manifest_has_distinct_pairs_and_both_claim_classes():
    cases = json.loads(public.FIXTURE.read_bytes())
    assert len({case["pmid"] for case in cases}) == len(cases) == 4
    for case in cases:
        assert {claim[2] for claim in case["claims"]} == {"support", "flag"}
        assert len(case["claims"]) == 4
