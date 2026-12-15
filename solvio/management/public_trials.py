"""Pinned public trial evidence, passage suggestions and paired citation checks."""

import json
import re
from pathlib import Path

import httpx
from django.conf import settings

from solvio import evidence
from solvio.cohort_reviews import digest
from solvio.review import cited_claims, validate_review
from solvio.search_http import EPMC
from solvio.study_passages import split_passages
from solvio.tool_registry import unique_object
from solvio.trial_comparison import comparison

from .investigations import rate

FIXTURE = settings.ROOT / "benchmarks" / "public_trials.json"
CACHE = settings.ROOT / "output" / "public-trials"


def fetch(pmid, nct):
    """Only these public identifiers from the shipped manifest leave the machine."""
    if not re.fullmatch(r"[1-9][0-9]{0,10}", pmid) or not re.fullmatch(r"NCT[0-9]{8}", nct):
        raise ValueError("Invalid public study identifiers.")
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        paper = (
            client.get(
                f"{EPMC}/search",
                params={
                    "query": f"EXT_ID:{pmid} AND SRC:MED",
                    "format": "json",
                    "resultType": "core",
                },
            )
            .raise_for_status()
            .json()
        )
        registry = (
            client.get(f"https://clinicaltrials.gov/api/v2/studies/{nct}").raise_for_status().json()
        )
    (article,) = paper["resultList"]["result"]
    # Retain only fields needed for replay, excluding contacts and results tables.
    protocol = registry["protocolSection"]
    return {
        "article": {
            key: article[key]
            for key in (
                "source",
                "pmid",
                "title",
                "abstractText",
                "pubTypeList",
                "commentCorrectionList",
            )
            if key in article
        },
        "protocolSection": {
            "identificationModule": {
                "nctId": protocol["identificationModule"]["nctId"],
                "briefTitle": protocol["identificationModule"]["briefTitle"],
            },
            "statusModule": {
                "lastUpdatePostDateStruct": protocol["statusModule"]["lastUpdatePostDateStruct"]
            },
            "outcomesModule": {
                "primaryOutcomes": [
                    {k: item.get(k) for k in ("measure", "timeFrame")}
                    for item in protocol["outcomesModule"]["primaryOutcomes"]
                ]
            },
        },
    }


def records(case, download):
    pmid, nct = case["pmid"], case["nct"]
    if not re.fullmatch(r"[a-f0-9]{64}", case["sha256"]):
        raise ValueError("Invalid evidence fingerprint.")
    path = CACHE / (case["sha256"] + ".json")
    cached = path.exists()
    if not cached and not download:
        raise ValueError(f"Missing public pair {pmid}. Use --fetch to populate the local cache.")
    data = json.loads(path.read_bytes()) if cached else fetch(pmid, nct)
    article = data["article"]
    paper = evidence.publication(article)
    registry = evidence.trial(data)
    date = data["protocolSection"]["statusModule"]["lastUpdatePostDateStruct"]["date"]
    if (
        not paper
        or not registry
        or article["source"] != "MED"
        or paper.get("publicationAlerts")
        or paper["key"] != f"PMID {pmid}"
        or registry["key"] != nct
        or date != case["updated"]
        or digest(
            [
                paper["key"],
                paper["excerpt"],
                registry["key"],
                date,
                registry["primaryOutcomes"],
                registry["primaryOutcomeCount"],
            ]
        )
        != case["sha256"]
    ):
        raise ValueError(f"Evidence changed for PMID {pmid}. Review the source before rescoring.")
    if not cached:
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    return paper, registry


def proposal(paper, registry):
    link, _ = evidence.trial_link([paper])
    data = comparison(
        {"traceTrial": True, "checkpoint": "approved", "registration": link},
        [paper, registry],
        [{"focus": evidence.TRIAL_FOCUS, "citations": [2]}],
    )
    return data["papers"][0] if data else None


def audit(statement, record, quote):
    # As in the synthetic benchmark, test the guardrails on proposed support.
    raw = json.dumps([{"index": 0, "verdict": "support", "quote": quote}])
    pairs = cited_claims(statement + " [1]")
    if len(pairs) != 1:
        raise ValueError("Expected a single cited claim.")
    (row,) = validate_review(pairs, [record], raw)
    if row.get("candidateQuote"):
        return "flag"
    if row["verdict"] != "support":
        raise ValueError("Invalid benchmark quote. Check the pinned source and passage index.")
    return "support"


def questions(cases, download):
    material, labels, predictions = {}, {}, {}
    for case in cases:
        pmid = case["pmid"]
        if pmid in material or not case["claims"]:
            raise ValueError("Use distinct papers, each with claim checks.")
        paper, registry = records(case, download)
        passages = split_passages(paper["excerpt"])
        suggestion = proposal(paper, registry)
        expected, predicted = {}, {}
        for field in ("primary", "window"):
            if type(case[field]) is not int or not 0 <= case[field] <= len(passages):
                raise ValueError(f"Invalid reference passage for PMID {pmid}.")
            expected[field] = case[field]
            # A missing comparison must never earn credit for a correct abstention.
            predicted[field] = (suggestion[field] or 0) if suggestion else None
        claims = {}
        for i, (source, statement, label) in enumerate(case["claims"], 1):
            key = f"claim{i}"
            if label not in ("flag", "support"):
                raise ValueError(f"Invalid reference judgment for PMID {pmid}.")
            if source == "registry":
                endpoint = registry["primaryOutcomes"][0]
                quote = f"{endpoint['measure']} ({endpoint['timeFrame']})"
                record = registry
            else:
                if type(source) is not int or not 1 <= source <= len(passages):
                    raise ValueError(f"Invalid claim passage for PMID {pmid}.")
                quote = passages[source - 1]
                record = paper
            claims[key] = {"statement": statement, "source": source}
            expected[key] = label
            predicted[key] = audit(statement, record, quote)
        material[pmid] = {
            "publication": paper["url"],
            "registration": registry["url"],
            "updated": case["updated"],
            "endpoints": registry["primaryOutcomes"],
            "passages": {str(i): text for i, text in enumerate(passages, 1)},
            "claims": claims,
        }
        labels[pmid], predictions[pmid] = expected, predicted
    return material, labels, predictions


def packet(material, labels):
    return {
        "instructions": (
            "Research evaluation only. Some statements are deliberately wrong. "
            "For primary select the passage explicitly defining the primary outcome. "
            "For window select the assessment time, or the stated duration of follow-up if "
            "no assessment time is given. Use 0 if no single passage qualifies. "
            "For claims enter support only if the cited passage alone supports the statement, "
            "otherwise flag. Registry refers to the first listed endpoint and time frame. "
            "Use skip for any item you cannot judge. Edit only reviewer and answers."
        ),
        "version": digest(material),
        "reviewer": "",
        "evidence": material,
        "answers": {k: dict.fromkeys(v) for k, v in labels.items()},
    }


def read_review(path, template):
    form = json.loads(Path(path).read_bytes(), object_pairs_hook=unique_object)
    if not isinstance(form, dict):
        raise ValueError("Expected a review packet.")
    reviewer = form.pop("reviewer", None)
    answers = form.pop("answers", None)
    if not isinstance(reviewer, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", reviewer):
        raise ValueError("Enter a reviewer code.")
    if digest(form) != digest(
        {k: v for k, v in template.items() if k not in ("reviewer", "answers")}
    ):
        raise ValueError("Packet or evidence differs. Start from the same unedited packet.")
    if not isinstance(answers, dict) or answers.keys() != template["answers"].keys():
        raise ValueError("Incomplete review packet.")
    for pmid, fields in answers.items():
        if not isinstance(fields, dict) or fields.keys() != template["answers"][pmid].keys():
            raise ValueError("Missing or extra review items.")
        for key, label in fields.items():
            if label == "skip":
                continue
            if key in ("primary", "window"):
                if type(label) is int and 0 <= label <= len(template["evidence"][pmid]["passages"]):
                    continue
            elif label in ("support", "flag"):
                continue
            raise ValueError(f"Invalid or missing answer for {pmid} / {key}.")
    return reviewer.casefold(), answers


def evaluate(download=False, export=False, reviews=None):
    cases = json.loads(FIXTURE.read_bytes(), object_pairs_hook=unique_object)
    if not cases:
        raise ValueError("No public cases to evaluate.")
    material, labels, predictions = questions(cases, download)
    template = packet(material, labels)
    if export:
        return template
    if reviews:
        (a, first), (b, second) = [read_review(path, template) for path in reviews]
        if a == b:
            raise ValueError("Use two distinct reviewer codes.")
    else:
        first = second = labels

    skipped, disagreements, results = [], [], []
    for pmid, fields in first.items():
        for key, expected in fields.items():
            other = second[pmid][key]
            if "skip" in (expected, other):
                skipped.append([pmid, key])
            elif expected != other:
                disagreements.append([pmid, key])
            else:
                predicted = predictions[pmid][key]
                results.append(
                    {
                        "pmid": pmid,
                        "item": key,
                        "expected": expected,
                        "predicted": predicted,
                        "correct": expected == predicted,
                    }
                )

    def metric(rows, good=True):
        return rate(sum(row["correct"] == good for row in rows), len(rows))

    return {
        "version": template["version"],
        "reference": "reviewer agreement" if reviews else "development labels",
        "manifestSha256": digest(cases),
        "summary": {
            "linked": rate(sum(p["primary"] is not None for p in predictions.values()), len(cases)),
            "agreement": rate(len(results), len(results) + len(disagreements)) if reviews else None,
            "skipped": len(skipped),
            "disagreements": len(disagreements),
            "primary": metric([r for r in results if r["item"] == "primary"]),
            "window": metric([r for r in results if r["item"] == "window"]),
            "missed": metric([r for r in results if r["expected"] == "flag"], False),
            "falseAlarms": metric([r for r in results if r["expected"] == "support"], False),
        },
        "skipped": skipped,
        "disagreements": disagreements,
        "results": results,
    }
