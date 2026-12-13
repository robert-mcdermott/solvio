"""Per-person high water marks for shared project digests."""

from django.db.models import Count, F, IntegerField, OuterRef, Subquery, Window
from django.db.models.functions import Coalesce

from .access import is_guest, projects
from .models import LiteratureWatch, WatchRead
from .search_http import WATCH_LIMIT


def annotated(watches, user):
    read = WatchRead.objects.filter(watch_id=OuterRef("pk"), user=user)
    return watches.annotate(
        acknowledged=Coalesce(Subquery(read.values("delivered")), 0, output_field=IntegerField())
    )


def unread(watch):
    return min(WATCH_LIMIT, max(0, watch.delivered - watch.acknowledged))


def project_count(project, user):
    return sum(unread(w) for w in annotated(project.watches.only("delivered"), user))


def pending(request):
    if not request.user.is_authenticated or is_guest(request.user):
        return LiteratureWatch.objects.none()
    return annotated(
        LiteratureWatch.objects.filter(project__in=projects(request)), request.user
    ).filter(delivered__gt=F("acknowledged"))


def alerts(request, limit):
    rows = list(
        pending(request)
        .annotate(newest=Coalesce("last_match", "success", "created"), total=Window(Count("pk")))
        .select_related("project")
        .only("delivered", "project__title")
        .order_by("-newest", "-id")[:limit]
    )
    return [
        {
            "id": w.pk,
            "project_id": w.project_id,
            "status": "watch",
            "title": w.project.title,
            "unread_since": w.newest,
            "delivered": w.delivered,
            "matches": unread(w),
        }
        for w in rows
    ], rows[0].total if rows else 0


def mark(user, watch):
    # Never move an existing receipt back, including races between open tabs.
    if not watch.delivered:
        return
    row, created = WatchRead.objects.get_or_create(
        user=user, watch=watch, defaults={"delivered": watch.delivered}
    )
    if not created and row.delivered < watch.delivered:
        WatchRead.objects.filter(pk=row.pk, delivered__lt=watch.delivered).update(
            delivered=watch.delivered
        )
