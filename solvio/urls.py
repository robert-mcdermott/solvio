import hashlib
import json
import mimetypes
import re

from django.conf import settings
from django.contrib import admin
from django.http import Http404, HttpResponse
from django.urls import path, re_path

from . import (
    analysis_plans,
    anndata_pilot,
    artifacts,
    bootstrap_pilot,
    branding,
    checkpoints,
    code_chat,
    dataset_copies,
    dataset_questions,
    dataset_records,
    datasets,
    evidence_templates,
    generated_pilot,
    investigation_report,
    lab_compute,
    lab_methods,
    labs,
    large_files,
    library_pilot,
    library_preparation,
    library_uploads,
    measurement_comparisons,
    nfcore,
    oidc,
    paper_comparisons,
    paper_questions,
    papers,
    pictures,
    projects,
    reproduce,
    research_files,
    research_tasks,
    retention,
    runs,
    saved_results,
    scatter_pilot,
    screening_rounds,
    shared_chats,
    studies,
    study_releases,
    study_table,
    study_validation,
    synthesis,
    terms,
    trial_comparison,
    views,
    visit_pilot,
    watches,
    worker_pool,
    worker_setup,
)


def index(request):
    page = settings.DIST / "index.html"
    if not page.exists():
        return HttpResponse("Run npm run build --prefix frontend to build Solvio.", status=503)
    return HttpResponse(
        page.read_bytes(),
        headers={
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "Cache-Control": "no-cache",
        },
    )


def asset(request, name):
    file = settings.DIST / "assets" / name
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", name) or not file.is_file():
        raise Http404
    return HttpResponse(
        file.read_bytes(),
        content_type=mimetypes.guess_type(name)[0],
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def pdf_asset(request, path):
    """Fonts, character maps and decoders for the page view of a PDF."""
    file = settings.DIST / "assets" / path
    if not file.is_file():
        raise Http404
    kind = {".js": "text/javascript", ".wasm": "application/wasm"}
    return HttpResponse(
        file.read_bytes(),
        content_type=kind.get(file.suffix, "application/octet-stream"),
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def python_asset(request, digest, name):
    # A stale page must never mix a new worker or template with an old runtime.
    folder = settings.DIST / "assets" / ("python-" + digest)
    try:
        manifest = (folder / "manifest.json").read_bytes()
        if hashlib.sha256(manifest).hexdigest() != digest:
            raise Http404
        expected = json.loads(manifest)[name]
        content = (folder / name).read_bytes()
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise Http404 from exc
    if hashlib.sha256(content).hexdigest() != expected:
        raise Http404
    mime = {
        ".mjs": "text/javascript",
        ".wasm": "application/wasm",
        ".py": "text/plain",
        ".json": "application/json",
    }
    return HttpResponse(
        content,
        content_type=mime.get((folder / name).suffix, "application/octet-stream"),
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "Content-Security-Policy": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; frame-ancestors 'none'",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )


urlpatterns = [
    path("api/worker", worker_pool.poll),
    path("api/worker/file", large_files.part),
    path("api/worker/files", large_files.kept),
    path("api/worker/setup", worker_setup.script),
    path("api/worker/enroll", worker_setup.enroll),
    path("api/worker/source", worker_setup.sources),
    path("api/worker/progress", worker_setup.progress),
    path("api/worker/ready", worker_setup.ready),
    path("api/workers", worker_setup.workers),
    path("api/workers/<int:pk>", worker_setup.worker),
    path("", index),
    path("assets/<str:name>", asset),
    re_path(
        r"^assets/(?P<path>pdf-[0-9.]+/(?:cmaps|iccs|standard_fonts|wasm)/[A-Za-z0-9_.-]+)$",
        pdf_asset,
    ),
    re_path(r"^assets/python-(?P<digest>[a-f0-9]{64})/(?P<name>[A-Za-z0-9_.-]+)$", python_asset),
    path("api/labs", labs.create_lab),
    path("api/lab", labs.manage_lab),
    path("api/lab/activity", labs.activity),
    path("api/lab/retention", retention.cleanup),
    path("api/pipeline-options", views.pipeline_options),
    path("api/nfcore", nfcore.inventory),
    path("api/workspace", views.workspace),
    path("api/branding/<str:mode>.png", branding.logo),
    path("api/auth/<slug:provider>/start", oidc.start),
    path("api/auth/<slug:provider>/callback", oidc.callback),
    path("api/account/<str:action>", views.account),
    path("api/conversations/<uuid:pk>", views.conversation),
    path("api/code/settings", code_chat.switch),
    path("api/code/inputs", code_chat.inputs),
    path("api/code/analyses", code_chat.start),
    path("api/code/analyses/<uuid:pk>", code_chat.attempts),
    path("api/code/analyses/<uuid:pk>/bundle.zip", code_chat.bundle),
    path("api/code/analyses/<uuid:pk>/files/<str:name>", code_chat.output),
    path("api/code/tasks", research_tasks.start),
    path("api/code/tasks/<uuid:pk>", research_tasks.act),
    path("api/code/tasks/<uuid:pk>/bundle.zip", research_tasks.bundle),
    *(
        path(f"api/code/tasks/<uuid:pk>/{name}", research_tasks.export, dict(name=name))
        for name in ("report.docx", "report.pdf", "estimates.png")
    ),
    path("api/code/reproduce", reproduce.start),
    path("api/code/methods", lab_methods.methods),
    path("api/code/methods/prepare", lab_methods.prepare_method),
    path("api/code/methods/<uuid:pk>", lab_methods.method),
    path("api/code/methods/<uuid:pk>/run", lab_methods.run),
    path("api/files", research_files.collection),
    path("api/conversations/<uuid:pk>/study-watch", study_releases.watch),
    path("api/files/validate-study", study_validation.check),
    path("api/files/uploads", library_uploads.start),
    path("api/files/uploads/<uuid:pk>", library_uploads.upload),
    path("api/files/uploads/<uuid:pk>/<int:number>", library_uploads.part),
    path("api/files/deleted", research_files.deleted),
    path("api/files/deleted/<uuid:pk>", research_files.recover),
    path("api/files/folders", research_files.folders),
    path("api/files/results", saved_results.save),
    path("api/files/<uuid:pk>", research_files.manage),
    path("api/files/versions/<uuid:pk>/preview", research_files.preview),
    path("api/files/versions/<uuid:pk>/copy", research_files.copy_version),
    path("api/files/versions/<uuid:pk>/picture", pictures.show),
    path("api/pictures/models", pictures.models),
    path("api/pictures/questions", pictures.start),
    path("api/pictures/questions/<uuid:pk>/<int:index>", pictures.asked),
    path("api/files/versions/<uuid:pk>/origin", saved_results.origin),
    path("api/files/versions/<uuid:library_pk>/anndata", anndata_pilot.inspect),
    path("api/files/versions/<uuid:pk>/audit", library_preparation.audit),
    path("api/files/versions/<uuid:pk>/verify-preparation", library_preparation.verify),
    path("api/files/versions/<uuid:pk>/prepare", library_preparation.prepare),
    path("api/files/versions/<uuid:pk>/summary", library_pilot.summary),
    path("api/files/versions/<uuid:pk>", research_files.download),
    path("api/projects", projects.create_project),
    path("api/projects/<uuid:pk>", projects.project_detail),
    path("api/projects/<uuid:pk>/shared", shared_chats.chats),
    path("api/projects/<uuid:pk>/shared/<uuid:key>", shared_chats.chats),
    path("api/projects/<uuid:pk>/screenings/conflicts", screening_rounds.review_conflict),
    path("api/projects/<uuid:pk>/screenings/cohorts", screening_rounds.assess_cohort),
    path("api/projects/<uuid:pk>/screenings/preview", screening_rounds.preview),
    path("api/projects/<uuid:pk>/screenings", screening_rounds.screenings),
    path("api/projects/<uuid:pk>/screenings/<uuid:key>", screening_rounds.screenings),
    path("api/projects/<uuid:pk>/measurements", measurement_comparisons.inventory),
    path("api/projects/<uuid:pk>/artifacts", artifacts.collection),
    path("api/projects/<uuid:pk>/artifacts/<uuid:revision>", artifacts.detail),
    path(
        "api/projects/<uuid:pk>/artifacts/<uuid:revision>/paired-change",
        anndata_pilot.inspect,
        {"grouped": True},
    ),
    path("api/projects/<uuid:pk>/export", projects.export_project),
    path("api/projects/<uuid:pk>/study", studies.study),
    path("api/projects/<uuid:pk>/evidence/templates", evidence_templates.templates),
    path("api/projects/<uuid:pk>/watches", watches.watches),
    path("api/projects/<uuid:pk>/evidence", study_table.table),
    path("api/projects/<uuid:pk>/evidence/extract", study_table.extract),
    path("api/projects/<uuid:pk>/terms", terms.suggest_terms),
    path("api/projects/<uuid:pk>/papers", projects.add_papers),
    path("api/projects/<uuid:pk>/papers/<uuid:paper_id>", projects.remove_paper),
    path("api/bookmarks", views.bookmark),
    path("api/analysis/datasets/review", datasets.review),
    path("api/analysis/datasets/import", datasets.retrieve),
    path("api/compute/<uuid:project>/coverage", lab_compute.coverage),
    path("api/compute/<uuid:project>", lab_compute.collection),
    path("api/compute/<uuid:project>/validate", lab_compute.validate_cohort),
    path("api/compute/<uuid:project>/<uuid:pk>", lab_compute.detail),
    path("api/compute/<uuid:project>/<uuid:pk>/dataset/<int:index>", lab_compute.save_dataset),
    path("api/compute/<uuid:project>/<uuid:pk>/programs", lab_compute.programs),
    path("api/compute/<uuid:project>/<uuid:pk>/inputs/<int:index>", lab_compute.intermediate),
    path("api/analysis/bootstrap/environments", bootstrap_pilot.environments),
    path("api/analysis/generated/review", generated_pilot.preview),
    path("api/analysis/generated", generated_pilot.jobs),
    re_path(r"^api/analysis/generated/(?P<key>[0-9a-f]{32})$", generated_pilot.detail),
    path("api/analysis/bootstrap/review", bootstrap_pilot.preview),
    path("api/analysis/bootstrap", bootstrap_pilot.jobs),
    re_path(r"^api/analysis/bootstrap/(?P<key>[0-9a-f]{32})$", bootstrap_pilot.detail),
    path("api/analysis/scatter/<uuid:turn>/review", scatter_pilot.preview),
    path("api/analysis/scatter/<uuid:turn>", scatter_pilot.jobs),
    path("api/analysis/scatter/<uuid:turn>/<str:key>", scatter_pilot.detail),
    path("api/analysis/anndata", anndata_pilot.inspect),
    path("api/analysis/anndata/coverage", anndata_pilot.inspect, {"grouped": True}),
    path("api/analysis/visits", visit_pilot.visits),
    path("api/analysis/visits/jobs", visit_pilot.jobs),
    re_path(r"^api/analysis/visits/jobs/(?P<key>[0-9a-f]{32})$", visit_pilot.detail),
    path("api/analysis/plan", analysis_plans.plan),
    path("api/chat", views.chat),
    path("api/notifications", runs.notifications),
    path("api/notifications/read", runs.acknowledge),
    path("api/runs", runs.history),
    path("api/runs/open", runs.open_runs),
    path("api/runs/<uuid:pk>/synthesis", synthesis.synthesis),
    path("api/runs/<uuid:pk>/analysis-report", investigation_report.analysis_report),
    path("api/runs/<uuid:pk>/report", investigation_report.report),
    path("api/runs/<uuid:pk>/evidence", runs.evidence),
    path("api/runs/<uuid:pk>/papers/<int:number>", papers.paper),
    path("api/whole-papers", papers.switch),
    path("api/public-datasets/copies", dataset_copies.copies),
    path("api/public-datasets/copies/<uuid:pk>", dataset_copies.cancel),
    path("api/public-datasets/groups", dataset_questions.ask),
    path("api/public-datasets/search", dataset_questions.search),
    path("api/public-datasets/<str:accession>", dataset_records.show),
    path("api/papers/questions", paper_questions.start),
    path("api/papers/updates", paper_questions.update),
    path("api/papers/more", paper_questions.more),
    path("api/papers/copies/<uuid:pk>", paper_questions.copies),
    path("api/papers/files/<uuid:pk>", paper_questions.status),
    path("api/papers/comparisons", paper_comparisons.start),
    path("api/papers/comparisons/<uuid:pk>", paper_comparisons.change),
    path("api/runs/<uuid:pk>/trial-review", trial_comparison.save),
    path("api/runs/<uuid:pk>/decision", checkpoints.decision),
    path("api/runs/<uuid:pk>/recheck", views.recheck),
    path("api/runs/<uuid:pk>/stop", views.stop),
    path("admin/", admin.site.urls),
]
