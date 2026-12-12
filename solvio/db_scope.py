"""PostgreSQL identity for protected research records, scoped to one transaction."""

from django.db import connection


def bind_workspace(user_id, lab_id=None):
    if connection.vendor != "postgresql":
        return
    if not connection.in_atomic_block:
        raise RuntimeError("Workspace context requires a transaction.")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('solvio.actor', %s, true), set_config('solvio.workspace', %s, true)",
            [str(user_id or ""), str(lab_id) if lab_id else "personal"],
        )
