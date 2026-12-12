"""Lab chat cleanup requires a short-lived preview of the same eligible batch."""

from datetime import timedelta
from hashlib import sha256

from django.core import signing
from django.db import connection, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import body, error, writable
from .db_scope import bind_workspace
from .labs import record
from .models import Conversation, Turn

BATCH_SIZE = 100
PREVIEW_SECONDS = 600
SALT = "solvio.lab.chat-retention.v1"


class Changed(Exception):
    pass


def batch(lab, cutoff, expected):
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


@require_POST
@transaction.atomic
def cleanup(request):
    lab = writable(request, owner_only=True)
    if not lab:
        raise Http404
    bind_workspace(request.user.pk, lab.pk)
    data = body(request)
    if not lab.retention_days or data.get("revision") != lab.revision:
        return error("Check the saved retention policy and reopen lab settings.", 409)
    cutoff = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=lab.retention_days
    )
    scope = [str(lab.pk), request.user.pk, lab.revision, lab.retention_days, cutoff.isoformat()]
    expected = None
    if data.get("action") == "delete":
        token = data.get("preview")
        if data.get("confirm") != "DELETE" or not isinstance(token, str) or len(token) > 1024:
            return error("Preview this batch and type DELETE to confirm.")
        try:
            bound, expected = signing.loads(token, salt=SALT, max_age=PREVIEW_SECONDS)
            if bound != scope or not expected:
                raise signing.BadSignature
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
    elif stats["chats"]:
        result["preview"] = signing.dumps([scope, digest], salt=SALT)
    return JsonResponse(result, headers={"Cache-Control": "no-store"})
