"""Read-only deployment check for the optional PostgreSQL profile."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

POLICIES = {
    "solvio_project": {"project_read", "project_create", "project_edit", "project_delete"},
    "solvio_paper": {"paper_read", "paper_add", "paper_remove"},
    "solvio_bookmark": {"bookmark_private"},
}


class Command(BaseCommand):
    help = "Verify the connected service login and PostgreSQL workspace policy installation."

    def add_arguments(self, parser):
        parser.add_argument("service", choices=["web", "worker"])

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            raise CommandError("This deployment check requires PostgreSQL.")
        if settings.INLINE_WORKER:
            raise CommandError("Set SOLVIO_INLINE_WORKER=0 when using separate service roles.")
        service = options["service"]
        role = "solvio_" + service
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_user, session_user,
                  rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
                  OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid)
                  OR EXISTS (SELECT FROM pg_class c WHERE c.relowner = r.oid)
                  OR has_schema_privilege('public', 'CREATE')
                  OR has_database_privilege(current_database(), 'CREATE')
                FROM pg_roles r WHERE rolname = current_user
            """)
            if cursor.fetchone() != (role, role, False):
                raise CommandError(f"Connect directly with the unprivileged {role} login.")
            for table, policies in POLICIES.items():
                cursor.execute(
                    """
                    SELECT c.relrowsecurity AND c.relforcerowsecurity AND row_security_active(c.oid),
                        has_any_column_privilege(c.oid, 'SELECT'),
                        has_table_privilege(c.oid, 'TRUNCATE'),
                        array_agg(p.polname),
                        bool_and(p.polroles = ARRAY['solvio_web'::regrole::oid])
                    FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid
                    WHERE c.relnamespace = 'public'::regnamespace AND c.relname = %s
                        AND pg_table_is_visible(c.oid)
                    GROUP BY c.oid
                """,
                    [table],
                )
                row = cursor.fetchone()
                if (
                    not row
                    or row[:3] != (True, service == "web", False)
                    or set(row[3]) != policies
                    or not row[4]
                ):
                    raise CommandError(f"Unexpected privileges or row policies on {table}.")
            if service == "worker":
                cursor.execute("""
                    SELECT has_column_privilege('auth_user','password','SELECT')
                        OR has_any_column_privilege('django_session','SELECT')
                        OR has_any_column_privilege('solvio_membership','UPDATE')
                        OR has_column_privilege('solvio_turn','question','UPDATE')
                        OR NOT has_column_privilege('solvio_turn','answer','UPDATE')
                """)
                if cursor.fetchone()[0]:
                    raise CommandError("Unexpected worker privileges.")
        self.stdout.write(self.style.SUCCESS(f"{role} passed the workspace profile checks."))
