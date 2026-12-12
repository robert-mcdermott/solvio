"""Allocation decisions use database state shared by independent workers."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.db import connection, connections
from django.utils import timezone

from solvio import worker
from solvio.models import Conversation, Lab, QueueDispatch, Turn

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
expire = async_to_sync(worker.expire)


@pytest.fixture
def jobs(settings):
    settings.WORKSPACE_CONCURRENCY = 0
    alice, bob = [User.objects.create_user(name) for name in ("alice", "bob")]
    labs = {name: Lab.objects.create(name=name, owner=alice) for name in ("A", "B")}

    def submit(workspace, member=None):
        lab = labs.get(workspace)
        owner = alice if (member or workspace) != "bob" else bob
        thread = Conversation.objects.create(owner=owner, lab=lab, title="Sample")
        return Turn.objects.create(thread=thread, mode="chat", question="Example")

    return submit


def finish(job, status="complete"):
    assert async_to_sync(worker.update_job)(job, status=status)


def test_balances_active_work_and_keeps_spare_capacity(jobs):
    a, b, c = jobs("A"), jobs("A", "bob"), jobs("A")
    other = jobs("B")
    p1, p2 = jobs("alice"), jobs("bob")
    assert [claim().pk for _ in range(6)] == [a.pk, other.pk, p1.pk, p2.pk, b.pk, c.pk]
    assert claim() is None
    expire()
    assert not QueueDispatch.objects.exists()


def test_serial_rotation_survives_sweep_and_worker_change(jobs):
    a1, a2, a3 = jobs("A"), jobs("A"), jobs("A")
    b1, b2 = jobs("B"), jobs("B")
    for expected in (a1, b1, a2, b2, a3):
        job = claim()
        assert job.pk == expected.pk
        finish(job)
        expire()
    assert not QueueDispatch.objects.exists()


def test_busy_workspace_yields_to_new_arrival(jobs):
    first, waiting = jobs("A"), jobs("A")
    assert claim().pk == first.pk
    newcomer = jobs("B")
    # B has no active job, so it gets the next free slot.
    assert claim().pk == newcomer.pk
    assert claim().pk == waiting.pk


def test_ties_use_stable_id_order(jobs):
    a, b = jobs("A"), jobs("A")
    Turn.objects.update(created=timezone.now())
    assert [claim().pk, claim().pk] == sorted([a.pk, b.pk])


@pytest.mark.parametrize("status", ["awaiting", "complete", "failed", "stopped"])
def test_slot_released_by_pause_or_completion(jobs, settings, status):
    settings.WORKSPACE_CONCURRENCY = 1
    first, second = jobs("A"), jobs("A", "bob")
    job = claim()
    assert job.pk == first.pk and claim() is None
    finish(job, status)
    assert claim().pk == second.pk


def test_concurrent_workers_respect_shared_cap(jobs, settings):
    if connection.vendor == "sqlite" and "memory" in connection.settings_dict["NAME"]:
        pytest.skip("Shared in-memory SQLite does not wait on concurrent table locks")
    settings.WORKSPACE_CONCURRENCY = 1
    first, second, other = jobs("A"), jobs("A"), jobs("B")
    gate = Barrier(4)

    def allocate():
        try:
            gate.wait(timeout=10)
            job = claim()
            return job.pk if job else None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: allocate(), range(4)))
    assert results.count(None) == 2
    assert set(results) == {first.pk, other.pk, None}
    assert Turn.objects.get(pk=second.pk).started is None
