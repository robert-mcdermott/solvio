"""Lab totals are separate from private turns. Never store prompts or outputs here."""

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .models import LabUsage


def record_calls(lab_id, route, calls, run_id=None):
    if not lab_id or not calls:
        return
    LabUsage.objects.bulk_create(
        [
            LabUsage(
                lab_id=lab_id,
                run_id=run_id,
                route=route.id,
                provider=route.provider,
                model=route.model,
                stage=call["stage"],
                input_tokens=call["input"],
                output_tokens=call["output"],
                usd=call["usd"],
            )
            for call in calls
        ]
    )


def today_by_model(lab):
    midnight = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return list(
        lab.model_usage.filter(recorded__gte=midnight)
        .values("route", "provider", "model")
        .annotate(
            calls=Count("id"),
            measured=Count("id", filter=Q(input_tokens__isnull=False, output_tokens__isnull=False)),
            priced=Count("usd"),
            input=Sum("input_tokens"),
            output=Sum("output_tokens"),
            estimatedUsd=Sum("usd"),
        )
        .order_by("route", "provider", "model")
    )
