"""Opt-in live evaluation. Run only as a separate process against disposable SQLite."""

import argparse
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def investigate(client, route, question, previous):
    from asgiref.sync import async_to_sync

    from solvio import worker
    from solvio.management.report_benchmark import LIMITS
    from solvio.models import Turn
    from solvio.search_policy import signature
    from solvio.sources import PUBMED

    link = {"thread": str(previous.thread_id), "planFrom": str(previous.pk)} if previous else {}
    response = client.post(
        "/api/chat",
        dict(
            question=question,
            mode="investigation",
            route=route,
            orchestrated=True,
            discovery=LIMITS,
            searchPolicy=signature(),
            **link,
        ),
        content_type="application/json",
    )
    if response.status_code != 202:
        raise RuntimeError(f"Question rejected ({response.status_code}).")
    turn = Turn.objects.get(pk=response.json()["id"])
    approved = False
    for _ in range(30):
        if turn.status == "awaiting":
            if approved or turn.plan["sources"] != [PUBMED] or turn.plan["discovery"] != LIMITS:
                raise RuntimeError("Unexpected proposal scope.")
            response = client.post(
                f"/api/runs/{turn.pk}/decision",
                {"decision": "approve", "reviewId": turn.plan["reviewId"]},
                content_type="application/json",
            )
            if response.status_code != 200:
                raise RuntimeError("Approval failed.")
            approved = True
        elif turn.status != "running":
            return turn
        job = async_to_sync(worker.claim)()
        if not job or job.pk != turn.pk:
            raise RuntimeError("Unexpected job.")
        async_to_sync(worker.execute)(job)
        turn.refresh_from_db()
        print(turn.status, turn.stage, len(turn.sources), flush=True)
    raise RuntimeError("Too many checkpoints.")


def run(args, db):
    import django
    from django.conf import settings

    django.setup()
    if Path(settings.DATABASES["default"]["NAME"]) != db or settings.INLINE_WORKER:
        raise RuntimeError("Expected the isolated benchmark database.")
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.test import Client

    from solvio.catalog import routes
    from solvio.cohort_reviews import digest
    from solvio.management.report_benchmark import load_cases

    route = routes().get(args.route)
    if not route or not route.cloud:
        raise RuntimeError("Select a cloud model route.")
    print(route.id, route.model, flush=True)
    call_command("migrate", verbosity=0)
    client = Client(HTTP_HOST="localhost")
    client.force_login(User.objects.create_user("benchmark"))
    cases = load_cases(args.manifest, args.case)
    args.output.mkdir(mode=0o700, parents=True)
    if args.manifest:
        (args.output / "manifest.json").write_text(json.dumps({"sha256": digest(cases)}))
    attempts = {}
    log = args.output / "attempts.json"
    for case in cases:
        print(case["id"], flush=True)
        previous = None
        attempts[case["id"]] = []
        for question in case["questions"]:
            turn = investigate(client, args.route, question, previous)
            attempts[case["id"]].append(
                {
                    "status": turn.status,
                    "stage": turn.stage,
                    "route": route.id,
                    "model": route.model,
                    "calls": len(turn.usage),
                    "searches": len(turn.searches),
                    "errors": sum(bool(s.get("failure") or s.get("error")) for s in turn.searches),
                }
            )
            log.write_text(json.dumps(attempts, indent=2))
            if turn.status != "complete":
                print("Incomplete round", turn.notice, flush=True)
                break
            previous = turn
        if previous:
            report = client.get(f"/api/runs/{previous.pk}/report")
            if report.status_code != 200:
                if report.status_code == 409:
                    # Surface the failing verification in this disposable benchmark only.
                    from collections import defaultdict

                    from solvio import investigation_report
                    from solvio.models import Turn

                    chain = investigation_report.lineage(Turn.objects.all(), previous)
                    investigation_report.package(
                        investigation_report.snapshot(chain, defaultdict(list))
                    )
                raise RuntimeError(f"Report unavailable ({report.status_code}).")
            from solvio.management.commands.replay_investigation import verified_replay

            package = report.json()
            replay = package["replay"]
            path = args.output / (case["id"] + ".json")
            path.write_text(json.dumps(replay, ensure_ascii=False, indent=2))
            rebuilt = verified_replay(path)
            if rebuilt["markdown"] != package["markdown"]:
                raise RuntimeError("Rebuilt Markdown differs from the original export.")
            path.with_suffix(".md").write_bytes(rebuilt["markdown"].encode())
            print(path, replay["sha256"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", required=True, help="Live cloud route. Charges may apply.")
    parser.add_argument(
        "--output", required=True, type=Path, help="New directory for private replays"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        help="Public questions approved for live submission. Keep the file outside the output folder.",
    )
    parser.add_argument("--case")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / "evaluation.sqlite3"
        os.environ.update(
            DJANGO_SETTINGS_MODULE="solvio.settings",
            DATABASE_URL="sqlite:///" + str(db),
            SOLVIO_HOSTS="localhost",
            SOLVIO_SECRET_KEY=secrets.token_hex(32),
            SOLVIO_INLINE_WORKER="0",
            SOLVIO_WEB_SEARCH_PROVIDER="off",
            SOLVIO_CLOUD_ONLY="1",
        )
        run(args, db)


if __name__ == "__main__":
    main()
