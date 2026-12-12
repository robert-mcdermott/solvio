"""Lab activity writes use the current transaction's authenticated workspace."""

from django.db import connection
from django.utils import timezone


def record(lab, user, action, **detail):
    if not lab:
        return
    if connection.vendor == "postgresql":
        # INSERT ... RETURNING would require the writer to have owner-only read access.
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO solvio_labevent (lab_id,created,actor,action,detail) VALUES (%s,%s,%s,%s,%s)",
                [
                    lab.pk,
                    timezone.now(),
                    user.username,
                    action,
                    connection.ops.adapt_json_value(detail, None),
                ],
            )
        return
    lab.events.create(actor=user.username, action=action, detail=detail)
