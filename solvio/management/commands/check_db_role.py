"""Read-only deployment check for the optional PostgreSQL profile."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

POLICIES = {
    "solvio_studywatch": {"study_watch_cleanup", "study_watch_internal"},
    "solvio_libraryfile": {"file_read", "file_add", "file_edit", "file_remove"},
    "solvio_libraryfolder": {"folder_read", "folder_add", "folder_edit", "folder_remove"},
    "solvio_libraryversion": {"version_read", "version_add", "version_remove"},
    "solvio_libraryupload": {"upload_read", "upload_add", "upload_edit", "upload_remove"},
    "solvio_trialassessment": {"trial_read", "trial_add", "trial_remove"},
    "solvio_screeningconflictreview": {"conflict_read", "conflict_add", "conflict_remove"},
    "solvio_cohortassessment": {"cohort_read", "cohort_add", "cohort_remove"},
    "solvio_screeningresolution": {"resolution_read", "resolution_add", "resolution_remove"},
    "solvio_sharedchat": {"shared_read", "shared_add", "shared_remove"},
    "solvio_screeninground": {"round_read", "round_share", "round_submit", "round_remove"},
    "solvio_watchread": {"receipt_private"},
    "solvio_literaturewatch": {
        "watch_read",
        "watch_add",
        "watch_edit",
        "watch_delete",
        "watch_internal",
        "watch_due",
        "watch_run",
    },
    "solvio_evidencetemplate": {"template_read", "template_add", "template_remove"},
    "solvio_artifactrevision": {"artifact_read", "artifact_add", "artifact_remove"},
    "solvio_project": {"project_read", "project_create", "project_edit", "project_delete"},
    "solvio_paper": {"paper_read", "paper_add", "paper_remove", "paper_evidence"},
    "solvio_bookmark": {"bookmark_private"},
    "solvio_labbudget": {"budget_workspace", "budget_job"},
    "solvio_labusage": {
        "usage_owner",
        "usage_terms",
        "usage_analysis",
        "usage_extraction",
        "usage_job",
        "usage_reviewer",
        "usage_followup",
        "usage_multi_step",
        "usage_study_review",
        "usage_screening_batches",
    },
    "solvio_labevent": {"event_owner", "event_record"},
    "solvio_conversation": {"conversation_private", "conversation_internal", "conversation_job"},
    "solvio_turn": {
        "turn_read",
        "turn_create",
        "turn_stop",
        "turn_delete",
        "turn_internal",
        "turn_job_read",
        "turn_job_write",
    },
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
            cursor.execute("""
                SELECT has_table_privilege('public.solvio_datasetpermit', permission)
                FROM unnest(ARRAY['SELECT','INSERT','DELETE','UPDATE','TRUNCATE'])
                WITH ORDINALITY AS grants(permission,pos) ORDER BY pos
            """)
            if [row[0] for row in cursor.fetchall()] != [service == "web"] * 3 + [False, False]:
                raise CommandError("Unexpected dataset review privileges. Check datasets.sql.")
            cursor.execute("""
                SELECT has_column_privilege('solvio_paper','extraction','UPDATE'),
                       has_column_privilege('solvio_paper','evidence_version','UPDATE'),
                       has_column_privilege('solvio_paper','source','UPDATE')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False):
                raise CommandError("Unexpected paper review privileges. Check evidence.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_branding','SELECT'),
                       has_table_privilege('solvio_branding','UPDATE'),
                       has_table_privilege('solvio_branding','INSERT,DELETE,TRUNCATE')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False):
                raise CommandError("Unexpected branding privileges. Check branding.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_pipelineexecutionpolicy','SELECT'),
                       has_any_column_privilege('solvio_pipelineexecutionpolicy','UPDATE'),
                       has_table_privilege('solvio_pipelineexecutionpolicy','INSERT,DELETE,TRUNCATE')
            """)
            if cursor.fetchone() != (True, service == "web", False):
                raise CommandError(
                    "Unexpected pipeline policy privileges. Check execution_policy.sql."
                )
            cursor.execute("""
                SELECT has_table_privilege('solvio_runnerevent','INSERT'),
                       has_any_column_privilege('solvio_runnerevent','SELECT'),
                       has_any_column_privilege('solvio_runnerevent','UPDATE'),
                       has_table_privilege('solvio_runnerevent','DELETE,TRUNCATE')
            """)
            if cursor.fetchone() != (True, service == "web", False, False):
                raise CommandError("Unexpected runner event privileges. Check runner_events.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_evidencetemplate','INSERT'),
                       has_table_privilege('solvio_evidencetemplate','DELETE'),
                       has_any_column_privilege('solvio_evidencetemplate','UPDATE')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False):
                raise CommandError("Unexpected evidence template privileges. Check templates.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_literaturewatch','INSERT'),
                       has_table_privilege('solvio_literaturewatch','DELETE'),
                       has_column_privilege('solvio_literaturewatch','terms','UPDATE'),
                       has_column_privilege('solvio_literaturewatch','authorized_by','UPDATE'),
                       has_column_privilege('solvio_literaturewatch','digest','UPDATE'),
                       has_column_privilege('solvio_literaturewatch','through','UPDATE'),
                       has_column_privilege('solvio_literaturewatch','last_match','UPDATE'),
                       has_column_privilege('solvio_literaturewatch','delivered','UPDATE'),
                       has_column_privilege('solvio_watchread','delivered','UPDATE'),
                       has_column_privilege('solvio_watchread','user_id','UPDATE'),
                       has_table_privilege('solvio_watchread','INSERT'),
                       has_table_privilege('solvio_watchread','DELETE')
            """)
            if cursor.fetchone() != (
                service == "web",
                service == "web",
                False,
                service == "web",
                service == "worker",
                service == "worker",
                service == "worker",
                service == "worker",
                service == "web",
                False,
                service == "web",
                service == "web",
            ):
                raise CommandError(
                    "Unexpected literature watch privileges. Check watch_digests.sql."
                )
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE'),
                       has_column_privilege(c.oid,'next_run','UPDATE')
                FROM pg_proc p CROSS JOIN pg_class c WHERE c.oid='solvio_literaturewatch'::regclass
                AND p.oid=to_regprocedure('public.solvio_advance_watch(uuid,timestamptz,boolean)')
            """)
            if cursor.fetchone() != (True, service == "worker", service == "web"):
                raise CommandError("Unexpected watch scheduling privileges. Check watches.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_screeninground','INSERT'),
                       has_table_privilege('solvio_screeninground','DELETE'),
                       has_column_privilege('solvio_screeninground','second','UPDATE'),
                       has_column_privilege('solvio_screeninground','submitted','UPDATE'),
                       has_column_privilege('solvio_screeninground','first','UPDATE')
            """)
            if cursor.fetchone() != (service == "web",) * 4 + (False,):
                raise CommandError("Unexpected screening privileges. Check screening_rounds.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_screeningresolution','INSERT'),
                       has_table_privilege('solvio_screeningresolution','DELETE'),
                       has_table_privilege('solvio_sharedchat','INSERT'),
                       has_table_privilege('solvio_sharedchat','DELETE'),
                       has_any_column_privilege('solvio_screeningresolution','UPDATE'),
                       has_any_column_privilege('solvio_sharedchat','UPDATE'),
                       EXISTS (SELECT FROM pg_constraint WHERE conrelid='solvio_sharedchat'::regclass
                         AND confrelid='solvio_conversation'::regclass AND confdeltype='c')
            """)
            if cursor.fetchone() != (service == "web",) * 4 + (False, False, True):
                raise CommandError(
                    "Unexpected collaboration privileges. Check project_collaboration.sql."
                )
            cursor.execute("""
                SELECT has_table_privilege('solvio_cohortassessment','INSERT'),
                       has_table_privilege('solvio_cohortassessment','DELETE'),
                       has_any_column_privilege('solvio_cohortassessment','UPDATE')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False):
                raise CommandError("Unexpected cohort privileges. Check cohort_assessments.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_screeningconflictreview','INSERT'),
                       has_table_privilege('solvio_screeningconflictreview','DELETE'),
                       has_any_column_privilege('solvio_screeningconflictreview','UPDATE'),
                       has_column_privilege('solvio_screeninground','shared_criteria','UPDATE')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False, False):
                raise CommandError("Unexpected review privileges. Check screening_conflicts.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_trialassessment','INSERT'),
                       has_table_privilege('solvio_trialassessment','DELETE'),
                       has_any_column_privilege('solvio_trialassessment','UPDATE'),
                       EXISTS (SELECT FROM pg_constraint WHERE conrelid='solvio_trialassessment'::regclass
                         AND confrelid='solvio_turn'::regclass AND confdeltype='c')
            """)
            if cursor.fetchone() != (service == "web", service == "web", False, True):
                raise CommandError(
                    "Unexpected trial review privileges. Check trial_assessments.sql."
                )
            cursor.execute("""
                SELECT has_column_privilege('solvio_libraryfile','folder','UPDATE'),
                       has_column_privilege('solvio_libraryfile','deleted','UPDATE'),
                       has_column_privilege('solvio_libraryfile','lab_id','UPDATE'),
                       has_column_privilege('solvio_libraryupload','folder','UPDATE'),
                       has_column_privilege('solvio_libraryupload','parts','UPDATE'),
                       has_column_privilege('solvio_libraryupload','size','UPDATE'),
                       has_function_privilege(
                         to_regprocedure('public.solvio_space_role(uuid,integer,uuid)'),'EXECUTE')
            """)
            web = service == "web"
            if cursor.fetchone() != (web, web, False, web, web, False, web):
                raise CommandError("Unexpected file privileges. Check file_spaces.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_openarticle','SELECT'),
                       has_column_privilege('solvio_openarticle','used','UPDATE'),
                       has_column_privilege('solvio_openarticle','content','UPDATE'),
                       has_table_privilege('solvio_openarticle','INSERT'),
                       has_table_privilege('solvio_openarticle','DELETE'),
                       has_table_privilege('solvio_openarticle','TRUNCATE')
            """)
            if cursor.fetchone() != (True, True, not web, not web, not web, False):
                raise CommandError("Unexpected open paper privileges. Check open_papers.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_librarypaper','SELECT'),
                       has_table_privilege('solvio_librarypaper','DELETE'),
                       has_table_privilege('solvio_librarypaper','INSERT'),
                       has_any_column_privilege('solvio_librarypaper','UPDATE')
            """)
            if cursor.fetchone() != (web, web, False, False):
                raise CommandError("Unexpected PDF privileges. Check library_papers.sql.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_publicdataset','SELECT'),
                       has_table_privilege('solvio_publicdataset','INSERT'),
                       has_column_privilege('solvio_publicdataset','asked','UPDATE'),
                       has_column_privilege('solvio_publicdataset','content','UPDATE'),
                       has_table_privilege('solvio_publicdataset','DELETE'),
                       row_security_active('solvio_publicdataset'),
                       has_table_privilege('solvio_datasetcopy','SELECT'),
                       has_table_privilege('solvio_datasetcopy','DELETE'),
                       has_table_privilege('solvio_datasetcopy','INSERT'),
                       has_any_column_privilege('solvio_datasetcopy','UPDATE'),
                       has_table_privilege('solvio_studylist','SELECT'),
                       has_table_privilege('solvio_studylist','INSERT'),
                       has_column_privilege('solvio_studylist','content','UPDATE')
            """)
            studies = (True, True, True, not web, not web, True)
            expected = (*studies, web, web, False, False, True, not web, not web)
            if cursor.fetchone() != expected:
                raise CommandError(
                    "Unexpected public dataset privileges. Check public_datasets.sql."
                )
            for table, policies in POLICIES.items():
                cursor.execute(
                    """
                    SELECT c.relrowsecurity AND c.relforcerowsecurity AND row_security_active(c.oid),
                        has_any_column_privilege(c.oid, 'SELECT'),
                        has_table_privilege(c.oid, 'TRUNCATE'),
                        array_agg(p.polname),
                        bool_and(p.polroles = ARRAY[CASE
                            WHEN p.polname IN ('conversation_internal','turn_internal','study_watch_internal','watch_internal','project_pipeline_check','project_measurement_check') THEN c.relowner
                            WHEN p.polname IN ('artifact_job','measurement_job','expression_job','conversation_job','turn_job_read','turn_job_write','usage_job','usage_reviewer','usage_followup','usage_multi_step','usage_study_review','usage_screening_batches','budget_job','watch_due','watch_run') THEN 'solvio_worker'::regrole::oid
                            ELSE 'solvio_web'::regrole::oid END])
                    FROM pg_class c JOIN pg_policy p ON p.polrelid = c.oid
                    WHERE c.relnamespace = 'public'::regnamespace AND c.relname = %s
                        AND pg_table_is_visible(c.oid)
                    GROUP BY c.oid
                """,
                    [table],
                )
                row = cursor.fetchone()
                readable = service == "web" or table in (
                    "solvio_literaturewatch",
                    "solvio_turn",
                    "solvio_conversation",
                    "solvio_labbudget",
                )
                if table == "solvio_project" and row and "project_pipeline_check" in row[3]:
                    policies = policies | {"project_pipeline_check"}
                    cursor.execute("""
                        SELECT p.prosecdef AND p.proowner=c.relowner,
                               has_function_privilege('solvio_worker',p.oid,'EXECUTE'),
                               has_function_privilege('solvio_web',p.oid,'EXECUTE'),
                               has_any_column_privilege('solvio_worker',c.oid,'SELECT')
                          FROM pg_proc p, pg_class c
                         WHERE p.oid=to_regprocedure('public.solvio_pipeline_tick(integer,jsonb)')
                           AND c.oid='public.solvio_project'::regclass
                    """)
                    if cursor.fetchone() != (True, True, False, False):
                        raise CommandError("Unexpected project pipeline privileges.")
                if table == "solvio_project" and row and "project_measurement_check" in row[3]:
                    policies = policies | {"project_measurement_check"}
                    cursor.execute("""
                        SELECT p.prosecdef AND p.proowner=c.relowner,
                               has_function_privilege('solvio_worker',p.oid,'EXECUTE'),
                               has_function_privilege('solvio_web',p.oid,'EXECUTE'),
                               has_any_column_privilege('solvio_worker',c.oid,'SELECT')
                          FROM pg_proc p, pg_class c
                         WHERE p.oid=to_regprocedure('public.solvio_measurement_revision()')
                           AND c.oid='public.solvio_project'::regclass
                    """)
                    if cursor.fetchone() != (True, True, False, False):
                        raise CommandError("Unexpected measurement workflow privileges.")
                optional = {"artifact_job", "expression_job", "measurement_job"}
                if table == "solvio_artifactrevision" and row and optional.intersection(row[3]):
                    policies = policies | optional.intersection(row[3])
                    readable = True
                    cursor.execute("""
                        SELECT has_column_privilege('solvio_worker', 'solvio_artifactrevision', 'report', 'SELECT'),
                               has_column_privilege('solvio_worker', 'solvio_artifactrevision', 'table', 'SELECT'),
                               has_any_column_privilege('solvio_worker', 'solvio_artifactrevision', 'UPDATE,INSERT'),
                               has_table_privilege('solvio_worker', 'solvio_artifactrevision', 'DELETE,TRUNCATE')
                    """)
                    if cursor.fetchone() != (True, False, False, False):
                        raise CommandError("Unexpected project result privileges.")
                if (
                    not row
                    or row[:3] != (True, readable, False)
                    or set(row[3]) != policies
                    or not row[4]
                ):
                    raise CommandError(f"Unexpected privileges or row policies on {table}.")
            cursor.execute("""
                SELECT has_any_column_privilege('public.solvio_job_lease','SELECT,UPDATE,INSERT'),
                       has_table_privilege('public.solvio_job_lease','DELETE,TRUNCATE'),
                       has_function_privilege('public.solvio_claim()','EXECUTE'),
                       has_function_privilege(to_regprocedure('public.solvio_claim(integer)'),'EXECUTE'),
                       has_any_column_privilege('public.solvio_queuedispatch','SELECT,UPDATE,INSERT')
                         OR has_table_privilege('public.solvio_queuedispatch','DELETE,TRUNCATE'),
                       has_function_privilege('public.solvio_expire_jobs()','EXECUTE'),
                       has_column_privilege('solvio_worker','solvio_turn','retrieval','UPDATE'),
                       has_column_privilege('solvio_turn','retrieval','UPDATE'),
                       has_column_privilege('solvio_turn','started','UPDATE')
            """)
            if cursor.fetchone() != (
                False,
                False,
                False,
                service == "worker",
                False,
                service == "worker",
                True,
                service == "worker",
                False,
            ):
                raise CommandError("Unexpected queue privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_turn'::regclass
                AND p.oid=to_regprocedure('public.solvio_yield_investigation(uuid)')
            """)
            if cursor.fetchone() != (True, service == "worker"):
                raise CommandError("Missing investigation handoff or unexpected privileges.")
            cursor.execute("""
                SELECT has_column_privilege('solvio_turn','usage','UPDATE'),
                       has_table_privilege('solvio_labusage','INSERT'),
                       has_any_column_privilege('solvio_labusage','UPDATE'),
                       has_table_privilege('solvio_labusage','DELETE')
            """)
            if cursor.fetchone() != (service == "worker", True, False, False):
                raise CommandError("Unexpected usage accounting privileges.")
            cursor.execute("""
                SELECT has_table_privilege('solvio_labbudget','INSERT'),
                       has_column_privilege('solvio_labbudget','allowance','UPDATE'),
                       has_column_privilege('solvio_labbudget','reserve','UPDATE'),
                       has_column_privilege('solvio_labbudget','lab_id','UPDATE'),
                       has_column_privilege('solvio_labbudget','day','UPDATE'),
                       has_column_privilege('solvio_labbudget','held','UPDATE'),
                       has_column_privilege('solvio_labbudget','spent','UPDATE'),
                       has_table_privilege('solvio_labbudget','DELETE')
            """)
            if cursor.fetchone() != (service == "web",) * 4 + (True, True, True, False):
                raise CommandError("Unexpected lab budget privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_conversation'::regclass
                AND p.oid=to_regprocedure('public.solvio_retention(uuid,timestamptz,text)')
            """)
            if cursor.fetchone() != (True, service == "web"):
                raise CommandError("Missing lab retention function or unexpected privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE'),
                       has_column_privilege(c.oid,'started','UPDATE'),has_column_privilege(c.oid,'plan','UPDATE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_turn'::regclass
                AND p.oid=to_regprocedure('public.solvio_approve_search(uuid)')
            """)
            if cursor.fetchone() != (True, service == "web", False, service == "worker"):
                raise CommandError("Missing search approval function or unexpected privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_turn'::regclass
                AND p.oid=to_regprocedure('public.solvio_revise_followup(uuid,text,text[],text)')
            """)
            if cursor.fetchone() != (True, service == "web"):
                raise CommandError("Missing follow-up revision function or unexpected privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_turn'::regclass
                AND p.oid=to_regprocedure('public.solvio_screen_studies(uuid,text,text,jsonb)')
            """)
            if cursor.fetchone() != (True, service == "web"):
                raise CommandError("Missing study screening function or unexpected privileges.")
            cursor.execute("""
                SELECT p.prosecdef AND p.proowner=c.relowner,has_function_privilege(p.oid,'EXECUTE'),
                       has_column_privilege(c.oid,'unread_since','UPDATE')
                FROM pg_proc p CROSS JOIN pg_class c
                WHERE c.oid='public.solvio_turn'::regclass
                AND p.oid=to_regprocedure('public.solvio_acknowledge(uuid[],text[])')
            """)
            if cursor.fetchone() != (True, service == "web", service == "worker"):
                raise CommandError("Missing notification function or unexpected privileges.")
            cursor.execute("""
                SELECT count(*) FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                JOIN pg_proc p ON p.oid=t.tgfoid
                WHERE c.relnamespace='public'::regnamespace AND t.tgenabled IN ('O','A')
                AND p.prosecdef AND p.proowner=c.relowner
                AND (c.relname,t.tgname,p.proname) IN (
                  ('solvio_project','detach_chats','solvio_detach_project'),
                  ('solvio_lab','review_runs','solvio_review_runs'),
                  ('solvio_lab','stop_searches','solvio_stop_searches'),
                  ('solvio_turn','finish_job','solvio_finish_job'),
                  ('solvio_turn','protect_held_turn','solvio_guard_chat_delete'),
                  ('solvio_conversation','protect_held_chat','solvio_guard_chat_delete'))
            """)
            if cursor.fetchone()[0] != 6:
                raise CommandError("Missing or disabled research lifecycle triggers.")
            cursor.execute("""
                SELECT has_any_column_privilege('public.solvio_oidcidentity', 'SELECT'),
                       has_table_privilege('public.solvio_oidcidentity','INSERT'),
                       has_table_privilege('public.solvio_oidcidentity','DELETE'),
                       has_any_column_privilege('public.solvio_oidcidentity','UPDATE')
            """)
            if cursor.fetchone() != (service == "web",) * 3 + (False,):
                raise CommandError(
                    "Unexpected OIDC identity privileges. Check the PostgreSQL upgrade instructions."
                )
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
