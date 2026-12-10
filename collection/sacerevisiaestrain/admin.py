from django.utils.safestring import mark_safe

from collection.sacerevisiaestrain.models import (
    SaCerevisiaeStrainDoc,
    SaCerevisiaeStrainEpisomalPlasmid,
)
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
from compliance.gmo_register.models import GenTechMethod

from .search import SaCerevisiaeStrainQLSchema


class SaCerevisiaeStrainEpisomalPlasmidInline(ComplianceRelatedInlineAdminMixin):
    autocomplete_fields = ["plasmid", "compliance_projects"]
    model = SaCerevisiaeStrainEpisomalPlasmid
    verbose_name_plural = mark_safe(
        'Episomal plasmids <span style="text-transform:lowercase;">'
        '(highlighted in <span style="color:var(--accent)">yellow</span>, '
        "if present in the stocked strain</span>)"
    )
    verbose_name = "Episomal Plasmid"
    ordering = (
        "-present_in_stocked_strain",
        "id",
    )
    extra = 0
    fields = (
        "plasmid",
        "present_in_stocked_strain",
        "compliance_projects",
        "created_date",
        "destroyed_date",
    )

    def get_formset(self, request, obj=None, **kwargs):
        """Conditionally collapse the inline if there is stocked episomal plasmid"""
        self.classes = []

        if (
            obj is not None
            and not obj.episomal_plasmids.filter(
                sacerevisiaestrainepisomalplasmid__present_in_stocked_strain=True
            ).exists()
        ):
            self.classes = ["collapse"]

        formset = super().get_formset(request, obj, **kwargs)

        # Set the default value for gmo_gentech_methods to "transformation" if it exists in the formset
        if "gmo_gentech_methods" in formset.form.base_fields:
            transfection = GenTechMethod.objects.get(
                english_name__iexact="transformation"
            )
            formset.form.base_fields["gmo_gentech_methods"].initial = [transfection.pk]
        return formset


class SaCerevisiaeStrainDocInline(DocFileInlineMixin):
    """Inline to view existing Sa. cerevisiae strain documents"""

    model = SaCerevisiaeStrainDoc


class SaCerevisiaeStrainAddDocInline(AddDocFileInlineMixin):
    """Inline to add new Sa. cerevisiae strain documents"""

    model = SaCerevisiaeStrainDoc


class SaCerevisiaeStrainAdmin(
    SortAutocompleteResultsId,
    CustomGuardedModelAdmin,
    CollectionUserProtectionAdmin,
):
    djangoql_schema = SaCerevisiaeStrainQLSchema
    inlines = [
        GmoRegisterEntryInline,
        BiologicalAgentRegisterEntryInline,
        SaCerevisiaeStrainEpisomalPlasmidInline,
        LocationInline,
        AddLocationInline,
        SaCerevisiaeStrainDocInline,
        SaCerevisiaeStrainAddDocInline,
    ]

    def save_related(self, request, form, formsets, change):
        obj, history_obj = super().save_related(
            request,
            form,
            formsets,
            change,
        )

        plasmid_id_list = (
            obj.integrated_plasmids.all()
            | obj.cassette_plasmids.all()
            | obj.episomal_plasmids.filter(
                sacerevisiaestrainepisomalplasmid__present_in_stocked_strain=True
            )
        )
        if plasmid_id_list:
            obj.history_all_plasmids_in_stocked_strain = list(
                plasmid_id_list.order_by("id")
                .distinct("id")
                .values_list("id", flat=True)
            )
            obj.save_without_historical_record()

            history_obj.history_all_plasmids_in_stocked_strain = (
                obj.history_all_plasmids_in_stocked_strain
            )
            history_obj.save()

        # Clear non-relevant fields for in-stock episomal plasmids
        for (
            in_stock_episomal_plasmid
        ) in SaCerevisiaeStrainEpisomalPlasmid.objects.filter(
            sacerevisiae_strain__id=form.instance.id
        ).filter(present_in_stocked_strain=True):
            in_stock_episomal_plasmid.compliance_projects.clear()
