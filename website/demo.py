"""Run only in the disposable application copy created by capture.py."""

import json
import os
import socket
from pathlib import Path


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
model="gpt-5.4"
levels=["none","low","medium","high","xhigh"]
[[models]]
id="anthropic"
provider="anthropic"
model="claude-sonnet-4-6"
levels=["low","medium","high"]
[[models]]
id="bedrock"
provider="bedrock"
model="us.amazon.nova-2-lite-v1:0"
""")
    os.environ["SOLVIO_MODELS_FILE"] = str(models)
    import django
    import uvicorn

    django.setup()
    import numpy as np
    from django.conf import settings
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.test import Client

    from deploy.analysis.scatter import validate
    from solvio import scatter_pilot
    from solvio.models import Conversation, Paper, Project, Turn
    from solvio.visit_contract import digest

    if Path(settings.DATABASES["default"]["NAME"]) != root / ".solvio/solvio.sqlite3":
        raise RuntimeError("Only disposable SQLite is supported")
    call_command("migrate", interactive=False, verbosity=0)
    user = User.objects.create_user("mira")
    project = Project.objects.create(owner=user, title="Survey methods")
    thread = Conversation.objects.create(owner=user, title="Follow-up and survey scores")
    records = [
        (
            "Follow-up survey · Study protocol",
            "Each row represents one visit. Participants may contribute several visits. The survey uses the same scale at every visit. Record follow-up in months from enrollment.",
        ),
        (
            "Survey measures · Data dictionary",
            "Treat a blank field or NA as missing. For the scatter plot, exclude visits with either follow-up or score missing. Keep the excluded visits in the audit table.",
        ),
    ]
    Turn.objects.create(
        thread=thread,
        mode="research",
        status="complete",
        stage="Complete",
        question="How should we compare survey scores across follow-up visits?",
        provider="ollama",
        model="ergo:cloud",
        answer="""Start with a **scatter plot of survey score against months of follow-up**. Each point represents a visit [1].

### What to check

- **Missing values.** Exclude a visit from the plot if either measurement is missing. Report how many visits that removes [2].
- **Repeated visits.** One participant can contribute several points. A pooled correlation gives more weight to people with more visits [1].

To study change within a person, first check whether the table includes a participant identifier.""",
        sources=[
            dict(
                key=f"DEMO-{i}",
                kind="Document",
                title=title,
                detail="Survey methods · Synthetic example",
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
            "Measuring change across follow-up visits",
            "Survey responses were recorded at enrollment and at each follow-up. Analyses retained one score per visit and reported missing items by time point.",
        ),
        (
            2020,
            "Patterns of survey completion over twelve months",
            "The analysis compared response rates at three, six and twelve months. The denominator at each visit was the number of participants eligible for follow-up.",
        ),
        (
            2020,
            "A comparison of self-reported scores across visits",
            "The analysis paired each follow-up score with the same participant’s baseline survey.",
        ),
        (
            2021,
            "Longitudinal study design for patient surveys",
            "A protocol for tracking repeated observations.",
        ),
        (
            2022,
            "Participant retention in follow-up surveys",
            "Follow-up completion by visit window.",
        ),
        (
            2022,
            "Describing incomplete survey records",
            "A comparison of item and visit nonresponse.",
        ),
        (
            2022,
            "Visual summaries for repeated scores",
            "The report distinguishes visit and participant counts.",
        ),
        (
            2022,
            "Follow-up intervals and response burden",
            "Quarterly surveys were compared with annual surveys.",
        ),
        (
            2023,
            "Tracking changes in self-reported outcomes",
            "This study tracked a panel over six visits.",
        ),
        (
            2023,
            "Common sources of missing survey responses",
            "Missingness was reviewed by enrollment cohort.",
        ),
        (
            2024,
            "Comparing visit windows in survey studies",
            "The investigators compared three visit schedules.",
        ),
        (
            2024,
            "Reporting variation in visit timing",
            "The study reported median days between visits.",
        ),
        (
            2024,
            "Descriptive plots for incomplete records",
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
            authors="Survey methods team",
            type="Teaching example",
            doi="",
            url="",
        )
        for i, (year, title, excerpt) in enumerate(studies, 1)
    ]
    for entry in reversed(sources[:5]):
        Paper.objects.create(project=project, source=entry, fingerprint=digest(entry["key"]))
    papers = Conversation.objects.create(owner=user, title="Survey design over time")
    Turn.objects.create(
        thread=papers,
        mode="research",
        status="complete",
        stage="Complete",
        question="Which studies report how follow-up surveys were collected?",
        provider="ollama",
        model="ergo:cloud",
        answer="The first study describes visits [1]. The second reports eligibility at each follow-up [2]. Compare their denominators before combining results.",
        sources=sources,
        searches=[
            dict(
                kind="PubMed",
                query="longitudinal surveys AND follow-up",
                time="2026-01-12T10:30:00Z",
                count=len(sources),
                kept=len(sources),
                limit=20,
                citations=list(range(1, len(sources) + 1)),
            )
        ],
    )
    # A read-only fixture for the pilot. Generate the points directly, never execute
    # a string or connect the disposable application to a host runner.
    xyz = Conversation.objects.create(owner=user, title="Simulate a 3D point cloud")
    code = """import numpy as np
n = 1000
rng = np.random.default_rng(42)
x = rng.normal(0, 1, n)
y = rng.normal(0, 1, n)
z = 0.65 * x + rng.normal(0, 0.7, n)
points = np.column_stack((x, y, z))"""
    n, seed = validate(code)
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, n)
    y = rng.normal(0, 1, n)
    z = 0.65 * x + rng.normal(0, 0.7, n)
    run = dict(
        key="a" * 32,
        state="completed",
        pairs=n,
        created=1796126400,
        expires=1796212800,
        profile={"mode": "scatter"},
        selection=dict(code=code, seed=seed),
        sha256=digest(code),
        output=dict(points=np.column_stack((x, y, z)).tolist(), seed=seed, sha256=digest(code)),
    )

    async def saved_plot(method, path, payload=None):
        if method != "GET":
            raise ValueError("The demo plot is read-only")
        if path.endswith("/" + run["key"]):
            return run
        return {"jobs": [{k: run[k] for k in ("key", "state", "pairs", "created", "expires")}]}

    scatter_pilot.available = lambda request: True
    scatter_pilot.send = saved_plot
    Turn.objects.create(
        thread=xyz,
        mode="chat",
        status="complete",
        stage="Complete",
        provider="ollama",
        model="ergo:cloud",
        question="Plot 1,000 synthetic points in 3D with a positive relationship between X and Z.",
        answer="Review the synthetic coordinates.",
        plan={"scatter": True, "scatterCode": code},
    )
    client = Client()
    client.force_login(user)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        print(
            json.dumps(
                [
                    sock.getsockname()[1],
                    str(thread.pk),
                    client.cookies[settings.SESSION_COOKIE_NAME].value,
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


if __name__ == "__main__":
    main()
