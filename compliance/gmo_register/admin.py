from urllib.parse import urlencode

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import Prefetch, Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.safestring import mark_safe
from django.utils.text import capfirst
from djangoql.admin import DjangoQLSearchMixin
from simple_history.admin import SimpleHistoryAdmin

from common.actions import export_action_tsv, export_action_xlsx
from common.admin_site import admin_site
from compliance.utilities import (
    annotate_queryset_with_parent_species,
)

from .mixins import ComplianceAdminSiteMixin
from .models import (
    GenTechMethod,
    GmoRegisterEntry,
    Header,
    NucleicAcidPurity,
    NucleicAcidRisk,
    Project,
    ProjectUser,
    SequenceFeature,
    SequenceFeatureAlias,
    Species,
    ZkbsCellLine,
    ZkbsOncogene,
    ZkbsPlasmid,
)
from .search import GmoRegisterEntryQLSchema

User = get_user_model()


@admin.register(NucleicAcidPurity, site=admin_site)
class NucleicAcidPurityAdmin(admin.ModelAdmin):
    list_display = ("english_name", "german_name")
    list_display_links = ("english_name",)
    list_per_page = 25
    ordering = ["english_name"]


@admin.register(NucleicAcidRisk, site=admin_site)
class NucleicAcidRiskAdmin(admin.ModelAdmin):
    list_display = ("english_name", "german_name")
    list_display_links = ("english_name",)
    list_per_page = 25
    ordering = ["english_name"]


@admin.register(GenTechMethod, site=admin_site)
class GenTechMethodAdmin(admin.ModelAdmin):
    list_display = ("english_name", "german_name")
    list_display_links = ("english_name",)
    list_per_page = 25
    ordering = ["english_name"]
    search_fields = ["english_name"]


class ProjectUserInline(admin.TabularInline):
    # autocomplete_fields = ['user']
    model = ProjectUser
    verbose_name_plural = "users"
    verbose_name = "user"
    extra = 0
    template = "admin/tabular.html"

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Exclude certain users from the 'User' field

        if db_field.name == "user":
            kwargs["queryset"] = User.objects.exclude(is_system_user=True).order_by(
                "last_name"
            )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ProjectForm(forms.ModelForm):
    def clean(self):
        # For main S2 projects, check whether any information has been added to
        # genetic_work_classification
        if self.cleaned_data.get("safety_level", 0) == 2:
            if not self.cleaned_data.get("parent_project"):
                if not self.cleaned_data.get("genetic_work_classification"):
                    raise forms.ValidationError(
                        {
                            "genetic_work_classification": [
                                "For S2 projects, the classification of genetic work must be provided.",
                            ]
                        }
                    )

        return self.cleaned_data


@admin.register(Project, site=admin_site)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "short_title_english", "main_project", "model_search_link")
    list_display_links = ("title",)
    list_per_page = 25
    search_fields = ["id", "short_title"]
    autocomplete_fields = ["project_leader", "deputy_project_leader"]
    form = ProjectForm

    def add_view(self, request, extra_context=None):
        # Do not show any inlines in add_view

        self.inlines = []

        return super().add_view(request)

    def change_view(self, request, object_id, extra_context=None):
        """Override default change_view to show only desired fields"""

        # Show Users inline only if project has safety level 2
        if object_id:
            obj = Project.objects.get(pk=object_id)
            if obj:
                if obj.safety_level == 2:
                    self.inlines = [ProjectUserInline]
                else:
                    self.inlines = []

        self.fields = (
            "title",
            "short_title",
            "short_title_english",
            "parent_project",
            "safety_level",
            "project_leader",
            "deputy_project_leader",
            "objectives",
            "description",
            "donor_organims",
            "potential_risk_nuc_acid",
            "vectors",
            "recipient_organisms",
            "generated_gmo",
            "hazard_activity",
            "hazards_employee",
            "beginning_work_date",
            "end_work_date",
            "genetic_work_classification",
        )
        return super().change_view(request, object_id)

    @admin.display(description="")
    def model_search_link(self, instance):
        # Get all project titles for the main project and its sub-projects
        project_titles = [instance.short_title_english] + list(
            Project.objects.filter(parent_project_id=instance.id).values_list(
                "short_title_english", flat=True
            )
        )
        project_query = '", "'.join(project_titles)
        matching_entries = GmoRegisterEntry.objects.filter(
            Q(projects=instance) | Q(projects__parent_project=instance)
        )
        content_types = ContentType.objects.filter(
            pk__in=matching_entries.values("content_type_id")
        )

        links = []
        register_url = reverse("admin:compliance_gmoregisterentry_changelist")

        # Generate links for each content type and filter by project and record type.
        for content_type in content_types:
            model = content_type.model_class()
            if model is None:
                continue

            record_type = capfirst(model._meta.verbose_name)
            search_query = (
                f'project in ("{project_query}") and record_type = "{record_type}"'
            )
            query_string = urlencode({"q-l": "on", "q": search_query})
            links.append(
                (
                    f"{register_url}?{query_string}",
                    capfirst(model._meta.verbose_name_plural),
                )
            )

        # Sort the links by the display name
        links.sort(key=lambda link: link[1])

        return format_html_join(
            mark_safe(" | "),
            '<a href="{}">{}</a>',
            links,
        )

    @admin.display(description="Main project")
    def main_project(self, instance):
        return instance.parent_project


class SequenceFeatureAliasAdmin(admin.TabularInline):
    model = SequenceFeatureAlias
    verbose_name_plural = mark_safe(
        "aliases <span style='text-transform:none;'>- Must be identical (CASE-SENSITIVE!) to a feature name in a plasmid map for auto-detection to work</span>"
    )
    verbose_name = "alias"
    ordering = ("label",)
    extra = 0
    template = "admin/tabular.html"
    min_num = 1

    def get_formset(self, request, obj=None, **kwargs):
        #  Check that the minimum number of aliases is indeed 1
        formset = super().get_formset(request, obj=None, **kwargs)
        formset.validate_min = True
        return formset


class SequenceFeatureForm(forms.ModelForm):
    class Meta:
        model = SequenceFeature
        fields = "__all__"

    def clean(self):
        """Check if description is present for donor_organism_risk > 1"""

        donor_organisms = self.cleaned_data.get("donor_organism", None)
        donor_organisms = donor_organisms.all() if donor_organisms else None
        donor_organisms_names = (
            [org.unified_name for org in donor_organisms] if donor_organisms else []
        )

        max_risk_group = (
            donor_organisms.order_by("-risk_group")
            .values_list("risk_group", flat=True)
            .first()
            if donor_organisms
            and not (
                len(donor_organisms_names) == 1 and "none" in donor_organisms_names
            )
            else 0
        )

        description = self.cleaned_data.get("description", None)

        if max_risk_group > 1 and not description:
            self.add_error(
                "description",
                "If the donor organism's risk group is > 1, a description must be provided",
            )

        nuclei_acid_purity = self.cleaned_data.get("nuc_acid_purity", None)

        if nuclei_acid_purity:
            if (
                nuclei_acid_purity.english_name == "synthetic fragment"
                and not description
            ):
                self.add_error(
                    "description",
                    "If a sequence feature is a synthetic fragment, a description must be provided",
                )

        return self.cleaned_data


@admin.register(SequenceFeature, site=admin_site)
class SequenceFeatureAdmin(DjangoQLSearchMixin, admin.ModelAdmin):
    list_display = ("name", "get_donor_organism", "description", "get_aliass")
    list_display_links = ("name",)
    list_per_page = 25
    search_fields = ["name", "alias__label"]
    ordering = ["name"]
    autocomplete_fields = ["zkbs_oncogene", "donor_organism"]
    inlines = [SequenceFeatureAliasAdmin]
    form = SequenceFeatureForm
    actions = [export_action_xlsx, export_action_tsv]
    djangoql_schema = GmoRegisterEntryQLSchema
    djangoql_completion_enabled_by_default = False

    @admin.display(description="aliases")
    def get_aliass(self, instance):
        return ", ".join(instance.alias.all().values_list("label", flat=True))

    @admin.display(description="donor organism")
    def get_donor_organism(self, instance):
        return instance.donor_species_names_formatted()


@admin.register(ZkbsPlasmid, site=admin_site)
class ZkbsPlasmidAdmin(admin.ModelAdmin):
    list_display = ("name", "source", "purpose")
    list_display_links = ("name",)
    list_per_page = 25
    search_fields = ["name"]
    ordering = ["name"]

    def changelist_view(self, request, extra_context=None):
        # Check which user is request the page and if Lab Manager, Compliance Manager or superuser
        # show update record button

        extra_context = extra_context or {}

        if request.user.is_elevated_user or request.user.is_compliance_manager:
            extra_context["has_update_from_excel_permission"] = True
        else:
            extra_context["has_update_from_excel_permission"] = False

        return super().changelist_view(request, extra_context=extra_context)


@admin.register(ZkbsOncogene, site=admin_site)
class ZkbsOncogeneAdmin(admin.ModelAdmin):
    list_display = ("name", "synonym", "species", "risk_potential")
    list_display_links = ("name",)
    list_per_page = 25
    search_fields = ["name"]
    ordering = ["name", "synonym"]

    def changelist_view(self, request, extra_context=None):
        # Check which user is request the page and if Lab Manager, Compliance Manager or superuser
        # show update record button

        extra_context = extra_context or {}

        if request.user.is_elevated_user or request.user.is_compliance_manager:
            extra_context["has_update_from_excel_permission"] = True
        else:
            extra_context["has_update_from_excel_permission"] = False

        return super().changelist_view(request, extra_context=extra_context)


@admin.register(ZkbsCellLine, site=admin_site)
class ZkbsCellLineAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "synonym",
        "organism",
        "risk_potential",
        "origin",
        "virus",
        "genetically_modified",
    )
    list_display_links = ("name",)
    list_per_page = 25
    search_fields = ["name", "synonym"]
    ordering = ["name"]

    def changelist_view(self, request, extra_context=None):
        # Check which user is request the page and if Lab Manager, Compliance Manager or superuser
        # show update record button

        extra_context = extra_context or {}

        if request.user.is_elevated_user or request.user.is_compliance_manager:
            extra_context["has_update_from_excel_permission"] = True
        else:
            extra_context["has_update_from_excel_permission"] = False

        return super().changelist_view(request, extra_context=extra_context)


@admin.register(Header, site=admin_site)
class HeaderAdmin(admin.ModelAdmin):
    list_display = ("operator",)
    list_display_links = ("operator",)
    list_per_page = 25

    def add_view(self, request, extra_context=None):
        if Header.objects.all().exists():
            # Override default add_view to prevent addition of new records, one is enough!
            messages.error(request, "Nice try, you can only have one header")
            return HttpResponseRedirect("..")
        else:
            return super().add_view(request)


@admin.register(Species, site=admin_site)
class SpeciesAdmin(admin.ModelAdmin):
    list_display = ("name", "risk_group")
    list_display_links = ("name",)
    list_per_page = 25
    search_fields = ["latin_name", "common_name"]
    ordering = ["latin_name", "common_name"]
    fields = [
        "latin_name",
        "common_name",
        "risk_group",
        "show_for_cell_line",
        "show_for_other_bacterium_strain",
    ]

    @admin.display(description="name")
    def name(self, instance):
        return instance.unified_name


@admin.register(GmoRegisterEntry, site=admin_site)
class GmoRegisterEntryAdmin(
    SimpleHistoryAdmin, DjangoQLSearchMixin, ComplianceAdminSiteMixin, admin.ModelAdmin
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

    list_per_page = 25
    djangoql_schema = GmoRegisterEntryQLSchema

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        qs = annotate_queryset_with_parent_species(qs)

        return qs.select_related("content_type").prefetch_related(
            "content_object",
            Prefetch(
                "projects", queryset=Project.objects.select_related("parent_project")
            ),
        )

    @admin.display(description="Species", ordering="parent_species")
    def parent_species_formatted(self, obj):
        return obj.parent_species

    def get_fields(self, request, obj=None):
        if obj is None:
            return list(self.add_view_fieldsets)

        if obj.content_object and hasattr(
            obj.content_object, "_gmo_register_entry_fields"
        ):
            fields = (
                obj.content_object._gmo_register_entry_fields
                + self.obj_unmodifiable_fields
            )

        else:
            fields = self.change_view_fieldsets

        return ["content_object_formatted_link"] + list(fields)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False
