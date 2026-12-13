"""Immutable question sets. A template never stores paper content or reviewer decisions."""

import hashlib
import unicodedata
from typing import Literal
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from pydantic import Field, field_validator

from .access import body, error, projects, scope, workspace_transaction, writable
from .audit import record
from .models import EvidenceTemplate
from .tool_registry import Contract

MAX_CUSTOM = 8
RESERVED = {
    "study design",
    "population",
    "sample size",
    "methods",
    "outcomes",
    "limitations",
    "instrument",
    "assessment window",
    "enrolled",
    "analyzed",
    "missing data",
    "planned endpoint",
    "observed result",
}


class Definition(Contract):
    label: str = Field(min_length=1, max_length=60)
    question: str = Field(min_length=1, max_length=240)

    @field_validator("label", "question")
    @classmethod
    def clean(cls, value):
        if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value):
            raise ValueError
        value = " ".join(unicodedata.normalize("NFC", value).split())
        if not value:
            raise ValueError
        return value

    @property
    def key(self):
        # Align identical definitions across papers, never just matching labels.
        data = (self.label + "\n" + self.question).encode()
        return "custom_" + hashlib.sha256(data).hexdigest()[:24]


def check_names(fields):
    labels = {f.label.casefold() for f in fields}
    if len(labels) != len(fields) or labels & RESERVED:
        return error("Use distinct names that differ from the built-in fields.")


class SaveTemplate(Contract):
    name: str = Field(min_length=1, max_length=80)
    fields: list[Definition] = Field(min_length=1, max_length=MAX_CUSTOM)
    audience: Literal["personal", "project", "lab"]

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        return Definition.clean(value)


class TemplateChanged(Exception):
    pass


def sources(request, destination):
    available = projects(request)
    if lab := scope(request):
        # Restricted definitions can only be applied inside the original project.
        restricted = lab.restrictions.values("project_id")
        available = available.filter(Q(pk=destination) | ~Q(pk__in=restricted))
    return available


def resolve_template(request, pk, batch):
    if batch.templateId is None:
        return None
    try:
        key = UUID(batch.templateId)
    except ValueError as exc:
        raise TemplateChanged from exc
    saved = EvidenceTemplate.objects.filter(pk=key, project__in=sources(request, pk)).first()
    if not saved or saved.fields != [f.model_dump() for f in batch.fields or []]:
        raise TemplateChanged
    return {"id": str(saved.pk), "name": saved.name}


def describe(template):
    return {
        "id": str(template.pk),
        "name": template.name,
        "fields": template.fields,
        "created": template.created,
    }


@require_http_methods(["GET", "POST", "DELETE"])
@transaction.atomic
@workspace_transaction
def templates(request, pk):
    reading = request.method == "GET"
    lab = (
        scope(request, lock=True)
        if reading
        else writable(request, owner_only=request.method == "DELETE")
    )
    query = projects(request)
    destination = get_object_or_404(query if reading else query.select_for_update(), pk=pk)
    audience = (
        "personal"
        if not lab
        else "project"
        if lab.restrictions.filter(project_id=pk).exists()
        else "lab"
    )
    headers = {"Cache-Control": "no-store"}
    if reading:
        try:
            source = UUID(request.GET.get("source", str(pk)))
        except ValueError as exc:
            raise Http404 from exc
        available = sources(request, pk)
        project = get_object_or_404(available, pk=source)
        entries = [describe(item) for item in project.evidence_templates.all()]
        record(
            lab,
            request.user,
            "Evidence templates opened",
            project=str(source),
            records=len(entries),
        )
        return JsonResponse(
            {
                "templates": entries,
                "audience": audience,
                "canRemove": source == pk and (not lab or lab.role == "owner"),
                "sources": list(
                    available.filter(Q(pk=pk) | Q(evidence_templates__isnull=False))
                    .order_by("title", "id")
                    .distinct()
                    .values("id", "title")
                ),
            },
            headers=headers,
        )
    data = body(request)
    if request.method == "DELETE":
        if set(data) != {"id"} or not isinstance(data["id"], str):
            return error("Choose a template to remove.")
        try:
            key = UUID(data["id"])
        except ValueError as exc:
            raise Http404 from exc
        saved = get_object_or_404(destination.evidence_templates, pk=key)
        saved.delete()
        record(lab, request.user, "Evidence template removed", project=str(pk), template=str(key))
        return JsonResponse({"removed": str(key)}, headers=headers)
    try:
        proposal = SaveTemplate.model_validate(data)
    except ValueError:
        return error("Check the template name and provide one to eight field names and questions.")
    if proposal.audience != audience:
        return error("Project visibility changed. Reopen the template library before saving.", 409)
    if failure := check_names(proposal.fields):
        return failure
    names = list(destination.evidence_templates.values_list("name", flat=True))
    if len(names) >= 30:
        return error("A project holds up to 30 templates.")
    if any(name.casefold() == proposal.name.casefold() for name in names):
        return error("That template name is already in use. Choose a new name.", 409)
    saved = destination.evidence_templates.create(
        name=proposal.name, fields=[f.model_dump() for f in proposal.fields]
    )
    record(
        lab,
        request.user,
        "Evidence template saved",
        project=str(pk),
        template=str(saved.pk),
        fields=len(saved.fields),
    )
    return JsonResponse(describe(saved), status=201, headers=headers)
