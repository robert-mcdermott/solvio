"""Manual and daily lab cleanup share the same locked, bounded batch selection."""

from datetime import timedelta
from hashlib import sha256

from django.core import signing
from django.db import connection, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import body, error, writable
from .audit import record
from .db_scope import bind_workspace
from .models import Conversation, Lab, Turn

BATCH_SIZE = 100
PREVIEW_SECONDS = 600
SALT = "solvio.lab.chat-retention.v1"


class Changed(Exception):
    pass


def batch(lab, cutoff, expected):
    if lab.chat_hold or not lab.retention_days:
        raise Changed
    # Under forced RLS the web login can only see its actor's private chats.
    # Never infer a lab-wide count from that partial view.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT relrowsecurity FROM pg_class WHERE oid='solvio_conversation'::regclass"
            )
            if cursor.fetchone()[0]:
                cursor.execute(
                    "SELECT * FROM public.solvio_retention(%s,%s,%s)", [lab.pk, cutoff, expected]
                )
                chats, turns, attachments, more, digest = cursor.fetchone()
                if expected is not None and digest != expected:
                    raise Changed
                return dict(chats=chats, turns=turns, attachments=attachments, more=more), digest

    # Lab writes (including new turns) serialize on the lab row. Conversation
    # locks also exclude independent renames, moves and user-initiated deletes.
    protected = Turn.objects.filter(thread_id=OuterRef("pk")).filter(
        Q(status="running") | Q(created__gte=cutoff) | Q(started__gte=cutoff)
    )
    rows = list(
        Conversation.objects.select_for_update()
        .filter(lab=lab, updated__lt=cutoff)
        .filter(~Exists(protected))
        .order_by("updated", "id")
        .values_list("id", "updated")[: BATCH_SIZE + 1]
    )
    selected = rows[:BATCH_SIZE]
    ids = [pk for pk, _ in selected]
    counts = (
        Turn.objects.filter(thread_id__in=ids).aggregate(
            turns=Count("id"), attachments=Count("attachment")
        )
        if ids
        else {"turns": 0, "attachments": 0}
    )
    stats = dict(chats=len(ids), **counts, more=len(rows) > BATCH_SIZE)
    digest = sha256(repr((selected, stats)).encode()).hexdigest()
    if expected is not None:
        if not ids or digest != expected:
            raise Changed
        _, removed = Conversation.objects.filter(lab=lab, pk__in=ids).delete()
        if (
            removed.get("solvio.Conversation") != len(ids)
            or removed.get("solvio.Turn", 0) != counts["turns"]
        ):
            raise Changed
    return stats, digest


def cutoff_for(lab, now):
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=lab.retention_days
    )


def preview_scope(lab, cutoff):
    return [str(lab.pk), lab.owner_id, lab.revision, lab.retention_days, cutoff.isoformat()]


def read_preview(token, scope, salt):
    if not isinstance(token, str) or len(token) > 1024:
        raise signing.BadSignature
    bound, digest = signing.loads(token, salt=salt, max_age=PREVIEW_SECONDS)
    if bound != scope or not digest:
        raise signing.BadSignature
    return digest


def change_retention(lab, user, data):
    """Caller holds the lab row and increments the revision on success."""
    action = data["action"]
    if action == "retention":
        days = data.get("days")
        if "days" not in data or (
            days is not None and (type(days) is not int or not 1 <= days <= 36500)
        ):
            return error("Choose 1 to 36,500 whole days or leave the policy off.")
        lab.retention_days = days
        lab.retention_scheduled = False
        record(lab, user, "Chat retention updated", retentionDays=days)
        return None
    enabled = data.get("enabled")
    if type(enabled) is not bool:
        return error("Choose whether to enable this setting.")
    if action == "hold":
        if not enabled and data.get("confirm") != "RELEASE":
            return error("Type RELEASE to lift the chat hold.")
        lab.chat_hold = enabled
        lab.retention_scheduled = False
        record(lab, user, "Chat hold placed" if enabled else "Chat hold released")
        return None
    if enabled:
        if lab.chat_hold or not lab.retention_days:
            return error("Scheduling requires a saved policy with no chat hold.", 409)
        if data.get("confirm") != "SCHEDULE":
            return error("Type SCHEDULE to authorize daily cleanup.")
        cutoff = cutoff_for(lab, timezone.now())
        try:
            expected = read_preview(
                data.get("preview"), preview_scope(lab, cutoff), SALT + ".schedule"
            )
        except signing.BadSignature:
            return error("This preview is invalid or expired. Preview again.", 409)
        _, digest = batch(lab, cutoff, None)
        if digest != expected:
            return error("The eligible chats changed. Preview again before scheduling.", 409)
    lab.retention_scheduled = enabled
    record(
        lab,
        user,
        "Daily cleanup enabled" if enabled else "Daily cleanup disabled",
        days=lab.retention_days,
    )
    return None


@transaction.atomic
def daily_batch(lab_id, *, apply=False):
    """Recheck policy under lock for every lab, including after a concurrent run."""
    lab = Lab.objects.select_for_update().filter(pk=lab_id).first()
    if not lab or not lab.retention_scheduled or lab.chat_hold or not lab.retention_days:
        return None
    now = timezone.now()
    if lab.retention_last_run and lab.retention_last_run >= now.date():
        return None
    owner = lab.owner
    if not owner.is_active:
        return None
    bind_workspace(owner.pk, lab.pk)
    cutoff = cutoff_for(lab, now)
    stats, digest = batch(lab, cutoff, None)
    if apply:
        if stats["chats"]:
            stats, _ = batch(lab, cutoff, digest)
        lab.retention_last_run = now.date()
        lab.save(update_fields=["retention_last_run"])
        record(
            lab,
            owner,
            "Daily cleanup completed",
            scheduled=True,
            cutoff=cutoff.isoformat(),
            retentionDays=lab.retention_days,
            **stats,
        )
    return stats


@require_POST
@transaction.atomic
def cleanup(request):
    lab = writable(request, owner_only=True)
    if not lab:
        raise Http404
    bind_workspace(request.user.pk, lab.pk)
    data = body(request)
    if lab.chat_hold:
        return error("This lab has a chat hold. Cleanup is paused.", 409)
    if not lab.retention_days or data.get("revision") != lab.revision:
        return error("Check the saved retention policy and reopen lab settings.", 409)
    cutoff = cutoff_for(lab, timezone.now())
    scope = preview_scope(lab, cutoff)
    expected = None
    if data.get("action") == "delete":
        token = data.get("preview")
        if data.get("confirm") != "DELETE" or not isinstance(token, str) or len(token) > 1024:
            return error("Preview this batch and type DELETE to confirm.")
        try:
            expected = read_preview(token, scope, SALT)
        except signing.BadSignature:
            return error("This preview is invalid or expired. Preview again.", 409)
    elif data.get("action") != "preview":
        return error("Choose a retention action.")
    try:
        stats, digest = batch(lab, cutoff, expected)
    except Changed:
        transaction.set_rollback(True)
        return error("The eligible chats changed. Preview again before deleting.", 409)
    result = dict(**stats, cutoff=cutoff.isoformat(), retentionDays=lab.retention_days)
    if expected is not None:
        record(lab, request.user, "Expired lab chats deleted", **result)
    else:
        if stats["chats"]:
            result["preview"] = signing.dumps([scope, digest], salt=SALT)
        if not lab.retention_scheduled:
            result["schedulePreview"] = signing.dumps([scope, digest], salt=SALT + ".schedule")
    return JsonResponse(result, headers={"Cache-Control": "no-store"})
