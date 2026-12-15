from django import forms
from django.conf import settings
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path
from django.views.decorators.http import require_safe

from .branding import BrandingForm
from .models import (
    Branding,
    EntraIdentity,
    OIDCIdentity,
    PipelineExecutionPolicy,
    RunnerEvent,
    Turn,
)
from .oidc_config import valid_subject
from .runner_dashboard import dashboard

admin.site.site_header = "Solvio administration"


@admin.register(Turn)
class RunAdmin(admin.ModelAdmin):
    list_display = ("id", "created", "provider", "model", "reasoning", "mode", "status")
    list_filter = ("provider", "mode", "status")
    fields = ("id", "created", "started", "provider", "model", "reasoning", "mode", "status")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class EntraLinkForm(forms.ModelForm):
    class Meta:
        model = EntraIdentity
        fields = ("user", "object_id")

    def clean_object_id(self):
        oid = self.cleaned_data["object_id"]
        if (
            not oid.int
            or EntraIdentity.objects.filter(
                tenant_id=settings.ENTRA.tenant_id, object_id=oid
            ).exists()
        ):
            raise forms.ValidationError("Choose an unlinked, valid directory object ID.")
        return oid


class IdentityAdmin(admin.ModelAdmin):
    list_select_related = ("user",)
    setting = ""

    def has_module_permission(self, request):
        return bool(getattr(settings, self.setting) and request.user.is_superuser)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(EntraIdentity)
class EntraAdmin(IdentityAdmin):
    form = EntraLinkForm
    list_display = ("user", "tenant_id", "object_id", "created")
    search_fields = ("user__username", "object_id")
    fields = ("user", "object_id", "tenant_id", "created")
    readonly_fields = ("tenant_id", "created")
    setting = "ENTRA"

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = db_field.related_model.objects.filter(
                is_active=True, entraidentity=None
            ).exclude(username__startswith="guest-")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.tenant_id = settings.ENTRA.tenant_id
        super().save_model(request, obj, form, change)


class OIDCLinkForm(forms.ModelForm):
    issuer = forms.ChoiceField()
    subject = forms.CharField(
        max_length=255,
        strip=False,
        help_text="Exact, case-sensitive sub claim issued for this client.",
    )

    class Meta:
        model = OIDCIdentity
        fields = ("user", "issuer", "subject")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["issuer"].choices = [("", "Choose a provider")] + [
            (cfg.issuer, f"{cfg.label} ({cfg.issuer})") for cfg in settings.OIDC_PROVIDERS.values()
        ]

    def clean_subject(self):
        subject = self.cleaned_data["subject"]
        if not valid_subject(subject):
            raise forms.ValidationError("Enter a valid OpenID subject.")
        return subject


@admin.register(OIDCIdentity)
class OIDCAdmin(IdentityAdmin):
    setting = "OIDC_PROVIDERS"
    form = OIDCLinkForm
    list_display = ("user", "issuer", "subject", "created")
    search_fields = ("user__username", "issuer", "subject")
    fields = ("user", "issuer", "subject", "created")
    readonly_fields = ("created",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = db_field.related_model.objects.filter(is_active=True).exclude(
                username__startswith="guest-"
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Branding)
class BrandingAdmin(admin.ModelAdmin):
    form = BrandingForm
    change_form_template = "solvio/branding.html"
    list_display = ("__str__", "palette", "updated")
    fieldsets = (
        (
            "Public workspace identity",
            {"fields": ("organization", "palette", "light_accent", "dark_accent")},
        ),
        (
            "Logos",
            {
                "description": "Use a horizontal PNG, JPEG or WebP up to 2 MB. A single logo is shown on both backgrounds.",
                "fields": ("upload_light", "remove_light", "upload_dark", "remove_dark"),
            },
        ),
    )

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class LocalRunnerAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser and not settings.PRODUCTION

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RunnerEvent)
class RunnerDashboardAdmin(LocalRunnerAdmin):
    def has_change_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [
            path(
                "",
                self.admin_site.admin_view(require_safe(self.overview)),
                name="solvio_runnerevent_changelist",
            ),
        ]

    def overview(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        return TemplateResponse(
            request,
            "solvio/runner_dashboard.html",
            {
                **self.admin_site.each_context(request),
                "title": "Runner dashboard",
                "opts": self.model._meta,
                **dashboard(request.GET),
            },
        )


@admin.register(PipelineExecutionPolicy)
class ExecutionPolicyAdmin(LocalRunnerAdmin):
    change_form_template = "solvio/execution_policy.html"
    list_display = ("__str__", "personal_limit", "personal_minutes", "project_paused", "updated")
    readonly_fields = ("updated",)
    fieldsets = (
        (
            "Personal workspace · Week 8 fatigue",
            {
                "description": "Only the designated local account can run this synthetic workflow. Saving a change invalidates pending launch approvals. These controls cannot enable a runner or change its images, network or resource limits.",
                "fields": ("personal_limit", "personal_minutes"),
            },
        ),
        (
            "Project workflows · Differential abundance and measurements",
            {
                "description": "Each workflow requires its own operator settings. Differential abundance also requires lab approval.",
                "fields": ("project_paused", "updated"),
            },
        ),
    )

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)
