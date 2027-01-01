"""Run only in the disposable application copy created by capture.py."""

import json
import os
import socket
from datetime import timedelta
from pathlib import Path

import answers

# The lab that owns the demo's worker. Nothing listens there, so no program can run.
WORKERS = "5c0e2a4e-7d0b-4f0a-9a52-8d6f1f3b7c11"
CODE_IMAGE = "sha256:" + "c" * 64


def main():
    root = Path(__file__).resolve().parent
    if (
        not (root / ".demo-root").is_file()
        or (root / ".solvio").exists()
        or (root / ".env").exists()
    ):
        raise RuntimeError("Expected a new, isolated demo directory")
    os.environ["DJANGO_SETTINGS_MODULE"] = "solvio.settings"
    models = root / "demo-models.toml"
    models.write_text("""[[models]]
id="openai"
provider="openai"
model="gpt-6.2-sol"
levels=["low","medium","high","xhigh"]
[[models]]
id="anthropic"
provider="anthropic"
model="claude-haiku-5-5"
levels=["low","medium","high"]
[[models]]
id="sonnet"
provider="anthropic"
model="claude-sonnet-5-5"
levels=["low","medium","high"]
[[models]]
id="bedrock"
provider="bedrock"
model="us.anthropic.claude-haiku-5-5"
region="us-west-2"
levels=["low","medium","high"]
[[models]]
id="bedrock-sonnet"
provider="bedrock"
model="us.anthropic.claude-sonnet-5-5"
region="us-west-2"
levels=["low","medium","high"]
""")
    os.environ["SOLVIO_MODELS_FILE"] = str(models)
    policy = root / "demo-workers.json"
    policy.touch(mode=0o600)
    policy.write_text(
        json.dumps(
            dict(
                lab=WORKERS,
                public_sources=["0" * 64],
                images=["sha256:" + "a" * 64],
                code_images=[CODE_IMAGE],
                r_version="4.2.2",
            )
        )
    )
    os.environ["SOLVIO_WORKER_CONFIG"] = str(policy)
    os.environ["SOLVIO_COMPUTE_LABS"] = WORKERS
    import django
    import uvicorn

    django.setup()
    from django.conf import settings
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.test import Client
    from django.utils import timezone

    from solvio import expression_results, pubmed_inventory
    from solvio.access import Attachment
    from solvio.catalog import reviewer_snapshot, routes
    from solvio.evidence import preview_search
    from solvio.models import (
        ComputeAgent,
        Conversation,
        Lab,
        LiteratureWatch,
        Membership,
        Paper,
        Project,
        Turn,
    )
    from solvio.reporter import project as award_record
    from solvio.review import cited_claims, validate_review
    from solvio.search_policy import enabled_services, signature
    from solvio.study_review import candidates, sample, snapshot
    from solvio.visit_contract import digest
    from solvio.watches import POLICY
    from solvio.worker_setup import bundle

    if Path(settings.DATABASES["default"]["NAME"]) != root / ".solvio/solvio.sqlite3":
        raise RuntimeError("Only disposable SQLite is supported")
    call_command("migrate", interactive=False, verbosity=0)
    user = User.objects.create_user("mira")
    project = Project.objects.create(owner=user, title="Oncology outcomes")
    # Seed the saved results only. Building the guide never requires a live runner.
    comparison = expression_results.resolve(
        expression_results.Selection(digest=expression_results.DIGEST, comparison="reverse")
    )
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Synthetic expression results"),
        mode="chat",
        status="complete",
        stage="Saved in chat",
        question=comparison["chart"]["title"],
        provider="ollama",
        model="ergo:cloud",
        plan={"savedAnalysis": True},
        attachment=comparison,
    )

    # Aggregates from docs/examples/synthetic_anndata.py --longitudinal.
    paired = Conversation.objects.create(owner=user, title="Paired fluorescence changes")
    attachment = Attachment.model_validate(
        dict(
            name="analysis.txt",
            text="Synthetic example · Within-donor change in median fluorescence from week 0 to week 4 (AU). Cohort A: 9 of 10 pairs used, median 6. Cohort B: 7 of 7 pairs used, median −3. Descriptive only.",
            chart=dict(
                title="AnnData · Paired change",
                axis="fluorescence (AU)",
                synthetic=True,
                rows=[
                    dict(label="Cohort A (n=9/10)", value=6),
                    dict(label="Cohort B (n=7/7)", value=-3),
                ],
            ),
            figure=dict(
                kind="anndata",
                metric="Paired change",
                axis="fluorescence (AU)",
                visits="Week 4 minus week 0",
                rows=[
                    dict(label="Cohort A", used=9, total=10, quartiles=[5, 6, 7]),
                    dict(label="Cohort B", used=7, total=7, quartiles=[-4, -3, -2.5]),
                ],
            ),
        )
    )
    Turn.objects.create(
        thread=paired,
        mode="chat",
        status="complete",
        stage="Complete",
        question="AnnData · Paired change",
        provider="ollama",
        model="ergo:cloud",
        plan={"savedAnalysis": True},
        attachment=attachment.model_dump(mode="json", exclude_none=True),
    )
    thread = Conversation.objects.create(owner=user, title="Fatigue at week 8")
    records = [
        (
            "Oncology follow-up · Synthetic protocol",
            "Each row represents one participant. Record fatigue at baseline and week 8 on the same fictional scale from 0 to 100. Higher scores indicate greater fatigue.",
        ),
        (
            "Fatigue assessment · Data dictionary",
            "Treat a blank field or NA as missing. For each complete pair, subtract baseline from week 8. Report incomplete pairs separately by site.",
        ),
    ]
    Turn.objects.create(
        thread=thread,
        mode="research",
        status="complete",
        stage="Complete",
        question="How should we summarize changes in fatigue for the oncology group meeting?",
        provider="ollama",
        model="ergo:cloud",
        answer="""Report the **within-participant change in fatigue** from baseline to week 8. A negative change means a lower score on this scale [1].

### Checks for the group meeting

- **Pairing.** Verify one row per participant before subtracting baseline from week 8 [1, 2].
- **Missing scores.** Count incomplete pairs by site and explain who contributes to the estimate [2].

Show the individual changes alongside the mean. The table alone cannot tell us why a score changed.""",
        sources=[
            dict(
                key=f"DEMO-{i}",
                kind="Document",
                title=title,
                detail="Oncology outcomes · Synthetic example",
                excerpt=excerpt,
                authors="Example research team",
                type="Teaching record",
                doi="",
                url="",
            )
            for i, (title, excerpt) in enumerate(records, 1)
        ],
    )
    # Fictional teaching records with no links or real publication identifiers.
    studies = [
        (
            2019,
            "Measuring fatigue during oncology follow-up",
            "This was a prospective cohort study. Adults receiving outpatient cancer care completed fatigue surveys. Of 120 enrolled, 96 provided paired scores. We compared enrollment and week 8 scores within participants. Mean fatigue fell by 4 points at week 8. Missing visits may bias the estimate.",
        ),
        (
            2020,
            "Completion of fatigue assessments over twelve months",
            "We conducted a retrospective cohort study. Adults in a survivorship clinic completed fatigue surveys. Of 140 enrolled, 100 were eligible at month 12. We calculated completion among eligible participants at each visit. At month 12, 78 of 100 eligible participants returned a survey.",
        ),
        (
            2020,
            "Patient-reported fatigue at paired visits",
            "The analysis paired each follow-up score with the same participant’s baseline survey.",
        ),
        (
            2021,
            "Longitudinal symptom monitoring in cancer survivorship",
            "A protocol for tracking repeated observations.",
        ),
        (
            2022,
            "Retention in an oncology outcomes cohort",
            "Follow-up completion by visit window.",
        ),
        (
            2022,
            "Missing patient-reported outcomes in oncology",
            "A comparison of item and visit nonresponse.",
        ),
        (
            2022,
            "Visual summaries for repeated fatigue assessments",
            "The report distinguishes visit and participant counts.",
        ),
        (
            2022,
            "Fatigue reporting and assessment frequency",
            "Quarterly surveys were compared with annual surveys.",
        ),
        (
            2023,
            "Tracking cancer-related fatigue across visits",
            "This study tracked a panel over six visits.",
        ),
        (
            2023,
            "Missing fatigue assessments by enrollment site",
            "Missingness was reviewed by enrollment cohort.",
        ),
        (
            2024,
            "Comparing oncology follow-up windows",
            "The investigators compared three visit schedules.",
        ),
        (
            2024,
            "Timing of symptom reassessment after discharge",
            "The study reported median days between visits.",
        ),
        (
            2024,
            "Reporting incomplete symptom trajectories",
            "Charts included denominators for each time point.",
        ),
    ]
    sources = [
        dict(
            key=f"DEMO-{i:02}",
            kind="PubMed",
            publicationYear=year,
            title=title,
            detail=f"Fictional methods series · {year}",
            excerpt=excerpt,
            authors="Oncology outcomes team",
            type="Fictional study",
            doi="",
            url="",
        )
        for i, (year, title, excerpt) in enumerate(studies, 1)
    ]
    checked = timezone.now().replace(hour=8, minute=30, second=0, microsecond=0) - timedelta(days=1)
    matches = [sources[5], sources[6]]
    prior = checked - timedelta(days=7)
    LiteratureWatch.objects.create(
        project=project,
        authorized_by=user.pk,
        policy=POLICY,
        days=7,
        terms=["cancer survivorship", "fatigue"],
        next_run=checked + timedelta(days=7),
        success=checked,
        delivered=len(matches),
        last_match=checked,
        through=checked.date(),
        last={
            "time": checked.isoformat(),
            "from": (checked - timedelta(days=8)).date().isoformat(),
            "through": checked.date().isoformat(),
            "limit": 60,
            "previous": [
                {
                    "time": prior.isoformat(),
                    "from": (prior - timedelta(days=7)).date().isoformat(),
                    "through": prior.date().isoformat(),
                    "query": f"(cancer survivorship AND fatigue) AND hasabstract AND {prior - timedelta(days=7):%Y/%m/%d}:{prior:%Y/%m/%d}[crdt]",
                    "status": "partial",
                    "count": 4,
                    "checked": 1,
                    "kept": 1,
                    "added": 1,
                    "pages": 1,
                    "requests": 2,
                    "limit": 60,
                }
            ],
            "query": f"(cancer survivorship AND fatigue) AND hasabstract AND {checked - timedelta(days=8):%Y/%m/%d}:{checked:%Y/%m/%d}[crdt]",
            "count": 3,
            "kept": 3,
            "added": len(matches),
            "pages": 1,
            "checked": 3,
            "requests": 2,
        },
        digest=[{"source": item, "found": checked.isoformat()} for item in matches]
        + [{"source": sources[0], "found": prior.isoformat()}],
        seen=[item["key"] for item in [*matches, sources[0]]],
    )
    for entry in reversed(sources[:5]):
        Paper.objects.create(project=project, source=entry, fingerprint=digest(entry["key"]))
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Check source types"),
        mode="research",
        status="complete",
        stage="Complete",
        question="What does this study report, and where should I check for updates to the questionnaire?",
        provider="ollama",
        model="ergo:cloud",
        tools=["PubMed", "Web search"],
        sources=[
            {
                **sources[0],
                "title": "Fatigue after outpatient treatment",
                "excerpt": "The analysis included 96 paired observations at week 8.",
            },
            dict(
                kind="Web search",
                key="Web demo",
                detail="example.org · Search snippet · Retrieved 2026-02-12 UTC",
                service="DuckDuckGo",
                type="Search snippet",
                title="Example Fatigue Scale · Release notes",
                url="https://example.org/",
                excerpt="Fictional example. The instrument team lists questionnaire updates and release notes.",
                doi="",
                authors="",
            ),
        ],
        answer="The study reports **96 paired observations** at week 8 [1]. A web snippet points to release notes for the questionnaire [2]. Check the original release notes and the instrument version used by the study before comparing scores.",
        notice="Web results are search snippets. Open the original pages to verify dates and claims.",
    )
    awards = []
    for index, (title, org, pi, amount) in enumerate(
        [
            (
                "Remote fatigue assessment after treatment",
                "Example Research Center",
                "Morgan Lee",
                285000,
            ),
            ("Measuring fatigue during survivorship", "Sample University", "Dana Rivera", 192500),
            ("Patient-reported fatigue at annual visits", "Teaching Hospital", "Taylor Chen", None),
        ],
        1,
    ):
        source = award_record(
            {
                "appl_id": index,
                "project_num": f"DEMO-0{index}",
                "core_project_num": f"R01XX00000{index}",
                "project_title": title,
                "fiscal_year": 2026 if index < 3 else 2025,
                "award_amount": amount,
                "organization": {"org_name": org},
                "contact_pi_name": pi,
                "abstract_text": "Fictional award for demonstration only.",
            }
        )
        awards.append({**source, "url": "", "service": "NIH RePORTER"})
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Research funding"),
        mode="research",
        status="complete",
        stage="Complete",
        question="Which funded projects study fatigue after cancer treatment?",
        provider="ollama",
        model="ergo:cloud",
        tools=["NIH RePORTER"],
        sources=awards,
        searches=[
            dict(
                kind="NIH RePORTER",
                service="NIH RePORTER",
                query="cancer fatigue",
                time="2026-04-30T12:00:00Z",
                limit=5,
                count=3,
                kept=3,
                citations=[1, 2, 3],
            )
        ],
        answer="Two projects report fiscal year 2026 amounts [1] [2]. The earlier project has no amount listed [3]. All three records are fictional teaching examples.",
    )
    # A fictional publication inventory. The browser fixture blocks external lookups.
    entries = [
        (2025, "Follow-up after breast cancer treatment in a rural survivorship cohort"),
        (2025, "Return to work after adjuvant therapy in two regional cohorts"),
        (2025, "Measuring participation in survivorship clinics"),
        (2025, "Patient-reported symptoms one year after radiotherapy"),
        (2024, "Longitudinal symptom reporting after breast cancer treatment"),
        (2024, "Barriers to completing patient-reported outcome measures"),
        (2023, "A multicenter study of follow-up visits after cancer treatment"),
    ]
    rows = [
        dict(
            pmid=f"DEMO-{i}",
            year=year,
            title=title,
            journal="Example Oncology",
            abstract=True,
            excluded=False,
            alerts=[],
            doi="",
            exclusion="",
        )
        for i, (year, title) in enumerate(entries, start=1)
    ]
    ids = [r["pmid"] for r in rows]
    retrieved = "2026-04-30T12:00:00Z"
    projects = [
        dict(
            coreProject=f"R01XX00000{i}",
            applicationId=f"DEMO-0{i}",
            pmids=linked,
            linked=len(linked),
            reported=len(linked),
            checked=len(linked),
            time=retrieved,
        )
        for i, linked in enumerate((ids[:5], ids[::2] + [ids[5]]), start=1)
    ]
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Shared publications"),
        mode="research",
        status="complete",
        stage="Complete",
        question="Which survivorship studies are linked to both projects?",
        provider="ollama",
        model="ergo:cloud",
        tools=["PubMed", "NIH RePORTER"],
        plan=dict(
            policy=signature(),
            bibliography=dict(linkedIds=ids, years=[]),
            fundingLinks=dict(turn="demo", projects=projects),
        ),
        searches=[
            dict(
                kind="PubMed",
                service="NCBI",
                query="Seven fictional teaching records",
                time=retrieved,
                count=len(ids),
                kept=len(ids),
                citations=[],
                linkedInventory=True,
                bibliography=pubmed_inventory.summarize(rows, []),
            )
        ],
        answer="Three of seven fictional publications appear under both projects.",
    )
    papers = Conversation.objects.create(owner=user, title="Fatigue outcome reporting")
    Turn.objects.create(
        thread=papers,
        mode="research",
        status="complete",
        stage="Complete",
        question="How do oncology studies define the denominator for fatigue follow-up?",
        provider="ollama",
        model="ergo:cloud",
        answer="The first study describes visits [1]. The second reports eligibility at each follow-up [2]. Compare their denominators before combining results.",
        sources=sources,
        searches=[
            dict(
                kind="PubMed",
                query="oncology AND fatigue AND follow-up",
                time="2026-01-12T10:30:00Z",
                count=len(sources),
                kept=len(sources),
                limit=20,
                citations=list(range(1, len(sources) + 1)),
            )
        ],
    )
    # A fully synthetic completed review. No public or model requests in the demo.
    study = Conversation.objects.create(owner=user, title="Fatigue study review")
    queries = [
        dict(kind="PubMed", focus="Paired change", query="fatigue AND paired scores"),
        dict(kind="PubMed", focus="Survey completion", query="fatigue AND survey completion"),
    ]
    searches = [
        dict(**q, time="2026-01-12T10:30:00Z", count=1, kept=1, limit=6, citations=[n])
        for n, q in enumerate(queries, 1)
    ]
    # Deliberately overstate timing and causality in a fictional synthesis.
    passage = "Attendance was associated with a 4-point drop in fatigue at week 8."
    review_sources = [
        {**sources[0], "excerpt": sources[0]["excerpt"] + " " + passage},
        sources[1],
    ]
    claim_text = "Attendance caused a 4-point drop in fatigue at month 8 [1].\n\nAt month 12, 78 of 100 eligible participants returned a survey [2]."
    claims = validate_review(
        cited_claims(claim_text),
        review_sources,
        json.dumps(
            [
                {
                    "index": 0,
                    "verdict": "support",
                    "quote": passage,
                },
                {
                    "index": 1,
                    "verdict": "support",
                    "quote": "At month 12, 78 of 100 eligible participants returned a survey.",
                },
            ]
        ),
    )
    assert claims[0]["interpretationChecks"] and claims[0]["quantityChecks"]
    assert [row["verdict"] for row in claims] == ["unclear", "support"]
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Check assessment timing"),
        mode="deep",
        status="complete",
        stage="Complete",
        question="When did the two fictional cohorts measure fatigue and survey completion?",
        provider="ollama",
        model="ergo:cloud",
        sources=review_sources,
        searches=searches,
        answer=claim_text,
        review=claims,
        notice="Check the timing and causal wording against the original abstract.",
    )
    # A short quotation drops an adjacent limitation and assigns the wrong score.
    scores = "Fatigue fell by 4 points and pain fell by 2 points."
    limitation = "Satellite clinics did not return follow-up surveys."
    site_sources = [
        {
            **sources[0],
            "key": "DEMO-SITES",
            "title": "Symptom surveys across outpatient oncology clinics",
            "excerpt": "We compared paired symptom scores at follow-up. "
            + scores
            + " "
            + limitation,
        }
    ]
    site_answer = "Fatigue fell by 2 points and all clinics returned follow-up surveys [1]."
    site_review = validate_review(
        cited_claims(site_answer),
        site_sources,
        json.dumps([dict(index=0, verdict="support", quote=scores)]),
    )
    assert site_review[0]["siteContext"] == limitation and site_review[0]["quantityChecks"]
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Check clinic coverage"),
        mode="deep",
        status="complete",
        stage="Complete",
        question="How did fatigue change and which clinics returned follow-up surveys?",
        provider="ollama",
        model="ergo:cloud",
        plan={"policy": signature()},
        sources=site_sources,
        searches=[{**searches[0], "query": "fatigue AND pain AND outpatient surveys"}],
        answer=site_answer,
        review=site_review,
        reviewer=reviewer_snapshot(routes()["anthropic"], "medium"),
        notice="Check the fatigue estimate and which clinics contributed data.",
    )
    selected, skipped = sample(sources[:2], searches)
    first = dict(design=1, population=2, size=3, methods=4, outcomes=5, limitations=6)
    table = snapshot(selected, skipped, [first, first | {"limitations": None}])
    Turn.objects.create(
        thread=study,
        mode="investigation",
        status="complete",
        stage="Complete",
        question="Which denominator should we use for fatigue at follow-up?",
        provider="ollama",
        model="ergo:cloud",
        sources=sources[:2],
        searches=searches,
        plan=dict(
            studyReview=True,
            studyTable=table,
            checkpoint="approved",
            queries=queries,
            finished=[q["focus"] for q in queries],
            synthesisSaved=True,
        ),
        answer="**These fictional cohorts measure different outcomes.** The week 8 estimate uses 96 paired scores from 120 participants [1]. The month 12 survey completion rate uses the 100 eligible participants as its denominator [2]. Keep the two estimates separate.",
    )
    outcome_sources = [
        sources[0]
        | dict(
            key="DEMO-OUTCOME-A",
            title="Fatigue scores after outpatient cancer treatment",
            excerpt="We enrolled 120 adults receiving outpatient cancer care. The prespecified endpoint was change in the Example Fatigue Scale from baseline to week 8. The paired analysis included 96 participants with scores at both visits. We used complete-case analysis without imputation. Mean fatigue fell by 4 points at week 8.",
        ),
        sources[1]
        | dict(
            key="DEMO-OUTCOME-B",
            title="Survey participation in a survivorship cohort",
            excerpt="We enrolled 140 adult cancer survivors. At month 12, 100 eligible participants formed the denominator for survey completion. Of those participants, 78 returned the questionnaire. Nonresponse may have affected results.",
        ),
    ]
    selected, skipped = sample(outcome_sources, searches)
    outcome_table = snapshot(
        selected,
        skipped,
        [
            dict(
                population=1,
                instrument=2,
                window=2,
                enrolled=1,
                analyzed=3,
                missing=4,
                planned=2,
                outcomes=5,
            ),
            dict(
                population=1,
                instrument=None,
                window=2,
                enrolled=1,
                analyzed=2,
                missing=None,
                planned=None,
                outcomes=3,
            ),
        ],
        template="outcomes",
    )
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Follow-up denominators"),
        question="Who contributed to the fatigue and survey completion estimates?",
        mode="investigation",
        status="complete",
        stage="Complete",
        provider="ollama",
        model="ergo:cloud",
        sources=outcome_sources,
        searches=searches,
        plan=dict(
            studyReview=True,
            studyTemplate="outcomes",
            studyTable=outcome_table,
            checkpoint="approved",
            queries=queries,
            finished=[q["focus"] for q in queries],
            synthesisSaved=True,
        ),
        answer="**The two fictional cohorts answer different questions.** The fatigue analysis used 96 paired scores [1]. The survey completion denominator was 100 eligible participants [2].",
    )
    comparison_sources = [
        outcome_sources[0],
        sources[1]
        | dict(
            key="DEMO-COMPARE-B",
            title="Fatigue during an outpatient treatment course",
            excerpt="The cohort included 80 adults starting outpatient treatment. We administered the Example Fatigue Scale at baseline and week 8. Paired scores were available for 64 participants. We excluded incomplete pairs. Mean fatigue rose by 2 points at week 8.",
        ),
        sources[2]
        | dict(
            key="DEMO-COMPARE-C",
            title="Longer follow-up after outpatient treatment",
            excerpt="We enrolled 90 adults after treatment. We administered the Example Fatigue Scale at baseline and week 24. We analyzed 72 participants. We excluded incomplete pairs. Mean fatigue rose by 1 point at week 24.",
        ),
    ]
    comparison_searches = [
        searches[0] | dict(citations=[1, 2], count=2, kept=2),
        searches[1]
        | dict(citations=[3], focus="Later visits", query="fatigue AND outpatient AND follow-up"),
    ]
    selected, skipped = sample(comparison_sources, comparison_searches)
    comparison_table = snapshot(
        selected,
        skipped,
        [
            dict(
                population=1,
                instrument=2,
                window=2,
                enrolled=1,
                analyzed=3,
                missing=4,
                planned=2 if i == 1 else None,
                outcomes=5,
            )
            for i in selected
        ],
        template="outcomes",
        sources=comparison_sources,
    )
    summary = "In these fictional cohorts, mean fatigue fell by 4 points at week 8 [1]. It rose by 2 points at week 8 during treatment [2]. Check the timing of treatment before interpreting this difference. The third report describes week 24 [3]."
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Compare fatigue trajectories"),
        question="Do fatigue scores change in opposite directions at the same follow-up visit?",
        mode="investigation",
        status="complete",
        stage="Complete",
        provider="ollama",
        model="ergo:cloud",
        sources=comparison_sources,
        searches=comparison_searches,
        plan=dict(
            studyReview=True,
            studyTemplate="outcomes",
            studyTable=comparison_table,
            checkpoint="approved",
            synthesisSaved=True,
        ),
        answer=summary,
        reviewer=reviewer_snapshot(routes()["default"], "default"),
        review=validate_review(
            cited_claims(summary),
            comparison_sources,
            json.dumps(
                [
                    {"index": i, "verdict": "support", "quote": source["excerpt"].split(". ")[-1]}
                    for i, source in enumerate(comparison_sources)
                ]
            ),
        ),
    )
    screening_plan = dict(
        studyReview=True,
        screenStudies=True,
        screening=candidates(sources[:2]),
        reviewId="demo-screen",
        policy=signature(),
        sources=["PubMed"],
        steps=[dict(focus=q["focus"], terms=q["query"].split(" AND ")) for q in queries],
        checkpoint="ready",
        expires=(timezone.now() + timedelta(hours=24)).isoformat(),
        finished=[q["focus"] for q in queries],
    )
    screening_plan["queries"] = preview_search(screening_plan, enabled_services())
    Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Screen fatigue studies"),
        route_fingerprint=routes()["default"].fingerprint,
        mode="investigation",
        status="awaiting",
        stage="Screen studies",
        started=timezone.now(),
        question="Which studies report changes in fatigue scores at week 8?",
        provider="ollama",
        model="ergo:cloud",
        sources=sources[:2],
        searches=searches,
        plan=screening_plan,
    )
    # A second reviewer opens a different lab's shared evidence table.
    lead = User.objects.create_user("kai")
    lab = Lab.objects.create(owner=lead, name="Outcomes lab")
    Membership.objects.create(lab=lab, user=user, role="editor")
    shared = Project.objects.create(owner=lead, lab=lab, title="Fatigue follow-up")
    source = outcome_sources[0]
    paper = Paper.objects.create(project=shared, source=source, fingerprint=digest(source["key"]))
    reviewer = Client(HTTP_HOST="localhost")
    reviewer.force_login(lead)
    result = reviewer.post(
        f"/api/projects/{shared.pk}/evidence",
        dict(
            action="review",
            id=str(paper.pk),
            version=0,
            field="size",
            stage="first",
            passage=1,
            status="verified",
            note="Enrollment count at baseline.",
        ),
        content_type="application/json",
        HTTP_X_SOLVIO_LAB=str(lab.pk),
    )
    assert result.status_code == 200
    workers = Lab.objects.create(id=WORKERS, owner=lead, name="Analysis workers")
    setup = dict(
        code=True,
        builtin=False,
        limits=dict(cpus=4, memoryMB=8192, seconds=600, filesGB=50),
        connection="network",
        server="https://solvio.example.org",
        host="",
    )
    ComputeAgent.objects.create(
        lab=workers,
        alias="analysis-worker",
        token_hash="0" * 64,
        code_image=CODE_IMAGE,
        multipart=True,
        file_space=50 * 1024**3,
        cells=True,
        managed=True,
        setup=setup,
        ready=timezone.now(),
        facts=dict(
            code=True,
            builtin=False,
            limits=setup["limits"],
            code_image=CODE_IMAGE,
            release=bundle()[1],
            machine=dict(engine="docker", arch="x86_64", cpus=32, memoryMB=131072),
        ),
        # Keep the worker online for as long as the captures take.
        seen=timezone.now() + timedelta(hours=12),
    )
    ComputeAgent.objects.create(
        lab=workers,
        alias="gpu-worker",
        token_hash="1" * 64,
        image="sha256:" + "a" * 64,
        code_image=CODE_IMAGE,
        multipart=True,
        seen=timezone.now() - timedelta(hours=2),
    )
    ComputeAgent.objects.create(
        lab=workers,
        alias="lab-server",
        token_hash="2" * 64,
        managed=True,
        setup=setup,
        step="Checking containment with hostile and ordinary programs.",
        step_at=timezone.now() + timedelta(hours=12),
    )
    client = Client(HTTP_HOST="localhost")
    client.force_login(user)
    study = Project.objects.create(owner=user, title="Quitting smoking")
    for name in answers.ORDER:
        project = study if name in answers.STUDY else None
        answers.seed(root / "answers", name, user, workers, project)
    # The other scenes choose the first project on the list, so this one comes last.
    Project.objects.filter(pk=study.pk).update(updated=timezone.now() - timedelta(days=1))
    for name, note in answers.LIBRARY.items():
        table = (root / "docs/examples" / name).read_bytes()
        saved = client.post("/api/files", {"file": SimpleUploadedFile(name, table)})
        assert saved.status_code in (200, 201), saved.content
        file = next(f for f in saved.json()["files"] if f["name"] == name)
        noted = client.patch(
            "/api/files/" + file["id"],
            dict(previous=file["versions"][0]["id"], previousDescription="", description=note),
            content_type="application/json",
        )
        assert noted.status_code == 200, noted.content
    analyst = file_spaces(root, lead, workers)
    operator = Client()
    operator.force_login(User.objects.create_superuser("demo-admin"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        print(
            json.dumps(
                [
                    sock.getsockname()[1],
                    str(thread.pk),
                    client.cookies[settings.SESSION_COOKIE_NAME].value,
                    operator.cookies[settings.SESSION_COOKIE_NAME].value,
                    analyst.cookies[settings.SESSION_COOKIE_NAME].value,
                    analyst.lab,
                ]
            ),
            flush=True,
        )
        server = uvicorn.Server(
            uvicorn.Config(
                "solvio.asgi:application", access_log=False, log_level="error", proxy_headers=False
            )
        )
        server.run(sockets=[sock])


def file_spaces(root, lead, workers):
    """Give a second researcher files, saved results and a lab that shares files."""
    from asgiref.sync import async_to_sync
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test import Client

    from solvio import library_storage, pdf_files
    from solvio.labs import policy_for
    from solvio.models import Lab, LibraryFile, LibraryVersion, Membership, Project

    owner = User.objects.create_user("noor")
    approved = policy_for({"sonnet": []})
    lab = Lab.objects.create(owner=lead, name="Prevention lab", policy=approved)
    Membership.objects.create(lab=lab, user=owner, role="editor")
    for title in ("Airway study", "Support trial"):
        Project.objects.create(owner=lead, lab=lab, title=title)

    def signed_in(user):
        client = Client(HTTP_HOST="localhost")
        client.force_login(user)
        return client

    def put(client, name, data, folder="", note="", space=None):
        """Upload a file and describe it. Return the ID of its version."""
        head = dict(HTTP_X_SOLVIO_LAB=str(lab.pk)) if space else {}
        form = dict(file=SimpleUploadedFile(name, data), folder=folder)
        saved = client.post("/api/files", form | (dict(project="lab") if space else {}), **head)
        assert saved.status_code in (200, 201), saved.content
        file = next(
            f for f in saved.json()["files"] if (f["name"], f.get("folder", "")) == (name, folder)
        )
        version = file["versions"][0]["id"]
        if note:
            change = dict(previous=version, previousDescription="", description=note)
            noted = client.patch(
                "/api/files/" + file["id"], change, content_type="application/json", **head
            )
            assert noted.status_code == 200, noted.content
        return version

    # What a worker found in a synthetic file of 294 MiB. The file itself isn't kept here.
    cells = json.loads((root / "files/airway_cells.json").read_text())

    def cells_file(**space):
        file = LibraryFile.objects.create(
            name="airway_cells.h5ad",
            description="Airway cells of 24 people, half of them smokers",
            **space,
        )
        return LibraryVersion.objects.create(
            file=file,
            number=1,
            uploader=lead.pk if "lab" in space else owner.pk,
            store=library_storage.store_id(),
            suffix=".h5ad",
            columns=[c["name"] for c in cells["profile"]["columns"]],
            **cells,
        )

    client, colleague, versions = signed_in(owner), signed_in(lead), {}
    # A saved public study. Only its record is kept here, and not the table of patients.
    for saved in json.loads((root / "files/kidney_study.json").read_text()):
        kept = {k: saved.pop(k) for k in ("name", "description", "folder")}
        file = LibraryFile.objects.create(owner=owner, **kept)
        version = LibraryVersion.objects.create(
            file=file, number=1, uploader=owner.pk, store=library_storage.store_id(), **saved
        )
        versions[file.name] = str(version.pk)
    for name, (folder, note) in answers.FILES.items():
        data = (root / "files" / name).read_bytes()
        versions[name] = put(client, name, data, folder, note)
        put(colleague, name, data, folder, note, space="lab")
    for name, example, note in (
        (
            "lung_function.csv",
            "synthetic-spirometry.csv",
            "Lung function before and after 3 months",
        ),
        ("crp_by_arm.csv", "synthetic-crp.csv", "CRP in mg/L by treatment arm, with age and BMI"),
    ):
        table = (root / "docs/examples" / example).read_bytes()
        put(client, name, table, note=note, space="lab")
    visits = b"visit,first_day,last_day\nenrolment,0,0\nweek 4,24,32\nweek 12,77,91\n"
    put(colleague, "visit_windows.csv", visits, "Protocols", "Days for each visit", space="lab")
    paper = (root / "files" / answers.PAPER).read_bytes()
    versions[answers.PAPER] = put(client, answers.PAPER, paper, "Papers", "A trial to compare with")

    async def nothing(row):
        """The made-up paper isn't in PubMed, and the demo asks no public service."""

    pdf_files.look_up = nothing
    assert async_to_sync(pdf_files.ready)(versions[answers.PAPER]).pages == 1
    versions["airway_cells.h5ad"] = str(cells_file(owner=owner).pk)
    cells_file(lab=lab)
    for name in answers.FILED:
        chat = answers.seed(root / "answers", name, owner, workers, versions=versions)
        if name == "pain":
            # Save its figure as a researcher would.
            step = chat.turns.get(plan__generated__label="Generated code · checks passed")
            figure = "adjusted_week12_pain_by_arm.png"
            saved = client.post(
                "/api/files/results",
                dict(turn=str(step.pk), file=figure, name="pain_by_arm.png", folder="Results"),
                content_type="application/json",
            )
            assert saved.status_code == 200, saved.content
    client.lab = str(lab.pk)
    return client


if __name__ == "__main__":
    main()
