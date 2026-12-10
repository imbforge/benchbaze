from django.contrib import admin
from django.utils.safestring import mark_safe

from collection.shared.admin import (
    AddLocationInline,
    BiologicalAgentRegisterEntryInline,
    CollectionUserProtectionAdmin,
    ComplianceRelatedInlineAdminMixin,
    CustomGuardedModelAdmin,
    GmoRegisterEntryInline,
    LocationInline,
    SortAutocompleteResultsId,
)
from common.admin import (
    AddDocFileInlineMixin,
    DocFileInlineMixin,
)
from compliance.models import GenTechMethod, Species

from .models import CellLineDoc, CellLineEpisomalPlasmid, CellLineVirusTransient
from .search import CellLineQLSchema


class CellLineDocAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
    )
    list_display_links = (
        "id",
        "name",
    )
    list_per_page = 25
    ordering = ["id"]

    def has_module_permission(self, request):
        """Hide module from Admin"""
        return False

    def get_readonly_fields(self, request, obj=None):
        """Override default get_readonly_fields"""

        if obj:
            return [
                "name",
                "description",
                "date_of_test",
                "cell_line",
                "created_date_time",
            ]

    def add_view(self, request, extra_context=None):
        """Override default add_view to show only desired fields"""

        self.fields = ["name", "description", "cell_line", "comment", "date_of_test"]
        return super().add_view(request)

    def change_view(self, request, object_id, extra_context=None):
        """Override default change_view to show only desired fields"""

        self.fields = [
            "name",
            "description",
            "date_of_test",
            "cell_line",
            "comment",
            "created_date_time",
        ]
        return super().change_view(request, object_id)


class CellLineDocInline(DocFileInlineMixin):
    """Inline to view existing cell line documents"""

    model = CellLineDoc
    fields = ["description", "date_of_test", "get_doc_short_name", "comment"]
    readonly_fields = fields[:-1]


class AddCellLineDocInline(AddDocFileInlineMixin):
    """Inline to add new cell line documents"""

    model = CellLineDoc
    fields = ["description", "date_of_test", "name", "comment"]


class CellLineEpisomalPlasmidInline(ComplianceRelatedInlineAdminMixin):
    autocomplete_fields = ["plasmid", "compliance_projects"]
    model = CellLineEpisomalPlasmid
    verbose_name_plural = mark_safe(
        'Transiently transfected plasmids <span style="text-transform:lowercase;">'
        '(virus packaging plasmids are highlighted in <span style="color:var(--accent)">'
        "yellow</span>)</span>"
    )
    verbose_name = "Episomal Plasmid"
    extra = 0
    fields = (
        "plasmid",
        "s2_work_episomal_plasmid",
        "compliance_projects",
        "created_date",
        "destroyed_date",
    )

    def get_formset(self, request, obj=None, **kwargs):
        """Conditionally collapse the inline if an episomal plasmid is for S2 work"""
        self.classes = []

        if (
            obj is not None
            and not obj.episomal_plasmids.filter(
                celllineepisomalplasmid__s2_work_episomal_plasmid=True
            ).exists()
        ):
            self.classes = ["collapse"]

        formset = super().get_formset(request, obj, **kwargs)
        if "gmo_gentech_methods" in formset.form.base_fields:
            transfection = GenTechMethod.objects.get(
                english_name__iexact="transfection"
            )
            formset.form.base_fields["gmo_gentech_methods"].initial = [transfection.pk]
        return formset


class CellLineVirusTransientInline(ComplianceRelatedInlineAdminMixin):
    extra = 0
    model = CellLineVirusTransient
    autocomplete_fields = ["virus_mammalian", "virus_insect", "compliance_projects"]
    fields = [
        ("virus_mammalian", "virus_insect"),
        "compliance_projects",
        "created_date",
        "destroyed_date",
    ]
    verbose_name_plural = "Viruses (transient)"
    verbose_name = "Virus (transient)"

    def get_formset(self, request, obj=None, **kwargs):
        """Conditionally collapse the inline if there are no viruses in the cell line with safety level > 1"""
        self.classes = []

        if (
            obj is not None
            and not obj.viruses_transient.filter(
                compliance_projects__safety_level__gt=1
            ).exists()
        ):
            self.classes = ["collapse"]

        formset = super().get_formset(request, obj, **kwargs)
        if "gmo_gentech_methods" in formset.form.base_fields:
            transduction = GenTechMethod.objects.get(
                english_name__iexact="transduction"
            )
            formset.form.base_fields["gmo_gentech_methods"].initial = [transduction.pk]
        return formset


class CellLineAdmin(
    SortAutocompleteResultsId,
    CustomGuardedModelAdmin,
    CollectionUserProtectionAdmin,
):
    djangoql_schema = CellLineQLSchema
    inlines = [
        GmoRegisterEntryInline,
        BiologicalAgentRegisterEntryInline,
        CellLineEpisomalPlasmidInline,
        CellLineVirusTransientInline,
        LocationInline,
        AddLocationInline,
        CellLineDocInline,
        AddCellLineDocInline,
    ]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # For organism field, only show those species for
        # which show_in_cell_line_collect was ticked
        if db_field.name == "organism":
            kwargs["queryset"] = Species.objects.filter(show_for_cell_line=True)

        return super().formfield_for_foreignkey(db_field, request, **kwargs)
