from django.contrib import admin
from djangoql.admin import DjangoQLSearchMixin

from common.admin import SimpleHistoryWithSummaryAdmin
from compliance.biological_agent_register.models import BiologicalAgentRegisterEntry
from compliance.biological_agent_register.search import (
    BiologicalAgentRegisterEntryQLSchema,
)
from compliance.biological_agent_register.utilities import (
    annotate_queryset_with_parent_species,
)
from common.admin_site import admin_site


@admin.register(BiologicalAgentRegisterEntry, site=admin_site)
class BiologicalAgentRegisterEntryAdmin(
    SimpleHistoryWithSummaryAdmin, DjangoQLSearchMixin, admin.ModelAdmin
):
    def __init__(self, model, admin_site):
        super().__init__(model, admin_site)

        self.list_display_links = getattr(model, "_list_display_links", ["id"])
        self.search_fields = getattr(model, "_search_fields", ["id"])
        self.list_display = getattr(model, "_list_display", None)
        self.obj_specific_fields = getattr(model, "_obj_specific_fields", [])
        self.obj_unmodifiable_fields = getattr(model, "_obj_unmodifiable_fields", [])
        self.add_view_fieldsets = getattr(model, "_add_view_fieldsets", [])
        self.change_view_fieldsets = getattr(model, "_change_view_fieldsets", [])
        self.autocomplete_fields = getattr(model, "_autocomplete_fields", [])
        self.actions = getattr(model, "_actions", [])
        self.list_filter = getattr(model, "_list_filter", [])
        self.ordering = getattr(model, "_ordering", ["-created_date_time"])
        self.readonly_fields = getattr(model, "_readonly_fields", [])

    djangoql_schema = BiologicalAgentRegisterEntryQLSchema

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        qs = annotate_queryset_with_parent_species(qs)

        # Optimize queries for content_object and content_type to reduce database hits
        return qs.select_related("content_type").prefetch_related("content_object")

    @admin.display(description="Parent Species", ordering="parent_species")
    def parent_species_formatted(self, obj):
        return obj.parent_species

    def get_fields(self, request, obj=None):
        if obj is None:
            return list(self.add_view_fieldsets)

        if obj.content_object and hasattr(
            obj.content_object, "_bioagent_register_entry_fields"
        ):
            fields = (
                obj.content_object._bioagent_register_entry_fields
                + self.obj_unmodifiable_fields
            )

        else:
            fields = self.change_view_fieldsets

        return ["content_object_formatted_link"] + list(fields)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False
