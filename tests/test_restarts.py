"""Shut the real worker down in the middle of a model call, then let another one carry on."""

import asyncio
import os
import signal
from dataclasses import replace
from decimal import Decimal

import pytest
from asgiref.sync import async_to_sync
from django.core.management import call_command
from django.utils import timezone

from solvio import code_chat, code_checks, worker
from solvio.catalog import routes
from solvio.management.commands import worker as command
from solvio.meter import Meter
from solvio.models import CodeRun, LabBudget, LabMethod, LabUsage, Turn
from solvio.outbound import before_inference
from tests.test_code_chat import (  # noqa: F401
    desk,
    final,
    native_pool,
    png,
    program,
    result,
    shared,
)
from tests.test_code_checks import begin, checked, report
from tests.test_lab_methods import EXAMPLE, bench, draft, on_example  # noqa: F401
from tests.test_research_tasks import (  # noqa: F401
    MAIN,
    PAPERS,
    lead,
    look,
    planned,
    reported,
    states,
)

pytestmark = pytest.mark.django_db
RESUMING = "Resuming after a restart"


@pytest.fixture
def restart(monkeypatch):
    """Start the worker, wait until a model is writing, and shut it down."""

    def shut_down(*replies):
        """Give these replies first and interrupt the call after them."""

        async def run():
            writing, left = asyncio.Event(), list(replies)

            async def generate(system, messages, **options):
                await before_inference(options["stage"])
                meter = Meter(options["route"], options["stage"])
                if left:
                    yield left.pop(0)
                    meter.report(1000, 100)
                    return
                yield "Here is the"
                writing.set()
                await asyncio.Event().wait()

            with monkeypatch.context() as patch:
                patch.setattr(code_chat, "generate", generate)
                task = asyncio.create_task(worker.serve())
                await asyncio.wait_for(writing.wait(), 10)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        async_to_sync(run)()

    return shut_down


def ask(d, **extra):
    return Turn.objects.get(pk=d.ask(**extra).json()["id"])


def test_a_question_continues_after_a_restart(desk, restart):  # noqa: F811
    d = desk
    turn = ask(d, headers={"HTTP_X_SOLVIO_LAB": str(d.lab.pk)})
    restart()
    turn.refresh_from_db()
    assert (turn.status, turn.started, turn.stage) == ("running", None, RESUMING), turn.notice
    # The interrupted call may be billed, so it counts even though its size is unknown.
    assert [(c["stage"], c["input"]) for c in turn.usage] == [("code1", None)]
    assert LabUsage.objects.filter(run_id=turn.pk).count() == 1
    d.script = [program()]
    d.step()
    d.run(result(), files={"plot.png": png()})
    # Interrupted again, this time while the model reads the result.
    restart()
    d.script = [final("B exceeded A by 3.0.")]
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and "B exceeded A by 3.0." in turn.answer
    # The program that had finished was not run again.
    assert len(plan["attempts"]) == len(plan["steps"]) == CodeRun.objects.count() == 1
    assert [c["stage"] for c in turn.usage] == ["code1", "code2", "code3", "code4"]
    assert LabUsage.objects.filter(run_id=turn.pk).count() == 4


def test_a_restart_during_the_checks_keeps_the_answer(desk, restart):  # noqa: F811
    d = desk
    d.script = [program()]
    turn = ask(d, check=True)
    d.step()
    d.run(checked(), files={"plot.png": png()})
    restart(final("B exceeded A by 3.0."))
    turn.refresh_from_db()
    assert (turn.status, turn.stage) == ("running", RESUMING)
    assert turn.plan["generated"]["prose"] == "B exceeded A by 3.0."
    # The call that finished is recorded with its size, even though its step wasn't.
    assert [c["input"] for c in turn.usage] == [1000, 1000, None]
    restart()
    d.script = [program("print('second')")]
    d.step()
    d.run(files={"checks.json": report()})
    d.run(result(estimates=[dict(name="Mean change, B minus A", value=3.1, low=-1, high=7)]),
          files={"plot.png": png()})  # fmt: skip
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["label"] == "Generated code · checks passed"
    names = [c["name"] for c in plan["checks"]]
    assert len(names) == len(set(names)) and code_checks.SECOND in names


def test_an_interrupted_call_keeps_its_budget_hold(desk, restart, monkeypatch):  # noqa: F811
    d = desk
    route = replace(routes()["default"], rates=(Decimal(1), Decimal(10)))
    for module in (worker, code_chat):
        monkeypatch.setattr(module, "routes", lambda: {"default": route})
    LabBudget.objects.create(
        lab=d.lab, allowance=1_000_000, reserve=50_000, day=timezone.now().date()
    )
    turn = ask(d, headers={"HTTP_X_SOLVIO_LAB": str(d.lab.pk)})
    # The first reply has no program, so the model is asked again and interrupted.
    restart("I will compare the arms.")
    budget = LabBudget.objects.get(lab=d.lab)
    # One call is paid. Nobody knows what the other cost, so its hold stays until midnight.
    assert (budget.held, budget.spent) == (50_000, 2000)
    d.script = [program()]
    d.step()
    budget.refresh_from_db()
    assert (budget.held, budget.spent) == (50_000, 4000)
    stages = LabUsage.objects.filter(run_id=turn.pk).values_list("stage", flat=True)
    assert sorted(stages) == ["code1", "code2", "code3"]


def test_restarts_cannot_repeat_a_call_without_end(desk, restart):  # noqa: F811
    d = desk
    turn = ask(d)
    for _ in range(worker.RESTARTS):
        restart()
        turn.refresh_from_db()
        assert turn.status == "running"
    restart()
    turn.refresh_from_db()
    assert (turn.status, turn.notice) == ("stopped", worker.SHUT_DOWN)
    assert len(turn.usage) == worker.RESTARTS + 1
    assert d.step() is None


def test_too_many_restarts_during_the_checks_keep_the_answer(desk, restart):  # noqa: F811
    d = desk
    turn = begin(d)
    d.run(files={"checks.json": report()})
    d.run(reason="error", stderr="KeyError: 'arm'")
    for _ in range(worker.RESTARTS + 1):
        restart()
    turn.refresh_from_db()
    assert turn.status == "complete" and "B exceeded A by 3.0." in turn.answer
    assert "The worker was interrupted." in turn.answer


def test_a_restart_leaves_other_turns_alone(desk):  # noqa: F811
    d = desk
    shut_down = async_to_sync(worker.shutdown_job)
    # The program is already queued, so there is nothing to resume.
    turn = ask(d)
    d.script = [program()]
    job = d.step()
    shut_down(job)
    turn.refresh_from_db()
    assert (turn.status, turn.stage) == ("running", "Waiting for a worker") and turn.started
    d.run(result(), files={"plot.png": png()})
    # Someone pressed Stop just before the worker shut down.
    job = async_to_sync(worker.claim)()
    assert d.client.post(f"/api/runs/{turn.pk}/stop").status_code == 200
    shut_down(job)
    turn.refresh_from_db()
    assert (turn.status, turn.notice) == ("stopped", "Generation stopped.")
    # An ordinary answer has no saved steps.
    plain = Turn.objects.create(thread=turn.thread, question="Why?", status="running", plan={})
    job = async_to_sync(worker.claim)()
    assert job.pk == plain.pk
    shut_down(job)
    plain.refresh_from_db()
    assert (plain.status, plain.notice) == ("stopped", worker.SHUT_DOWN)


def test_a_research_task_continues_after_a_restart(lead, restart):  # noqa: F811
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    restart()
    d.script = [planned(("Main comparison", MAIN))]
    d.step()
    task = look(root)
    assert root.status == "complete" and states(task) == [("Main comparison", "running")]
    restart()
    # The first thing a new worker does. It must not mistake the pause for the end of a step.
    async_to_sync(worker.expire)()
    assert look(root)["state"] == "running"
    d.analysis()
    restart()
    d.decide(next="report")
    restart()
    d.script = [reported()]
    d.step()
    task = look(root)
    assert task["state"] == "done" and "notice" not in task
    assert root.thread.turns.count() == 3


def test_an_interrupted_literature_step_waits_for_the_researcher(lead):  # noqa: F811
    d = lead
    root = d.begin(("Published trials", PAPERS, "literature"), ("Main comparison", MAIN))
    job = async_to_sync(worker.claim)()
    assert "generated" not in job.plan
    async_to_sync(worker.shutdown_job)(job)
    async_to_sync(worker.expire)()
    task = look(root)
    assert (task["state"], task["notice"]) == ("paused", worker.SHUT_DOWN)
    assert states(task)[0] == ("Published trials", "pending")
    assert d.act(root, "continue").status_code == 200
    assert states(look(root))[0] == ("Published trials", "running")


def test_making_a_method_continues_after_a_restart(bench, restart, monkeypatch):  # noqa: F811
    d = bench
    turn = Turn.objects.get(pk=d.prepare(d.analysis()).json()["id"])
    d.script = [draft()]
    d.step()
    d.run(files={"trial.csv": b"arm,change\n"})
    restart()
    d.script = [draft()]
    d.step()
    turn.refresh_from_db()
    assert [s["text"] for s in turn.plan["generated"]["steps"]] == [
        "The example needs a correction"
    ]
    d.run(files={"trial.csv": EXAMPLE.encode()})
    d.step()
    d.run(on_example())
    job = async_to_sync(worker.claim)()
    save = worker.update_job.func

    # Shut down just before the question closes. The method must not be saved twice.
    def cut_off(turn, **fields):
        if fields.get("stage") == "Method saved":
            raise asyncio.CancelledError
        return save(turn, **fields)

    with monkeypatch.context() as patch:
        patch.setattr(worker.update_job, "func", cut_off)
        with pytest.raises(asyncio.CancelledError):
            async_to_sync(worker.execute)(job)
    async_to_sync(worker.shutdown_job)(job)
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and LabMethod.objects.count() == 1
    assert len(turn.plan["generated"]["steps"]) == 3


def test_a_service_manager_can_stop_the_worker(monkeypatch):
    """systemd and Docker send SIGTERM, which ends a Python process without any clean-up."""
    done = []

    async def serve():
        try:
            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.sleep(5)
            done.append("not stopped")
        finally:
            # A second signal must not interrupt the clean-up.
            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.sleep(0.05)
            done.append("saved")

    # Without a handler the signal would end the test run.
    before = signal.signal(signal.SIGTERM, lambda *_: done.append("unhandled"))
    monkeypatch.setattr(command, "serve", serve)
    try:
        call_command("worker")
    finally:
        signal.signal(signal.SIGTERM, before)
    assert done == ["saved"]
