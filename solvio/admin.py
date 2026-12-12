from django.contrib import admin

from .models import Turn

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
