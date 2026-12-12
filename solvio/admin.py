from django import forms
from django.conf import settings
from django.contrib import admin

from .models import EntraIdentity, Turn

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


@admin.register(EntraIdentity)
class EntraAdmin(admin.ModelAdmin):
    form = EntraLinkForm
    list_display = ("user", "tenant_id", "object_id", "created")
    search_fields = ("user__username", "object_id")
    fields = ("user", "object_id", "tenant_id", "created")
    readonly_fields = ("tenant_id", "created")
    list_select_related = ("user",)

    def has_module_permission(self, request):
        return bool(settings.ENTRA and request.user.is_superuser)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = db_field.related_model.objects.filter(
                is_active=True, entraidentity=None
            ).exclude(username__startswith="guest-")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.tenant_id = settings.ENTRA.tenant_id
        super().save_model(request, obj, form, change)
