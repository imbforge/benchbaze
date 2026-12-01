import random
from datetime import timedelta

from django.contrib.postgres.fields import ArrayField
from django.db import models
from import_export.fields import Field
from simple_history.models import HistoricalRecords

from collection.shared.models import (
    ApprovalFieldsMixin,
    BaseCollectionModel,
    CommonCollectionModelPropertiesMixin,
    FormZFieldsMixin,
    GetNameBioagentRegisterRelatedMixin,
    HistoryDocFieldMixin,
    HistoryPlasmidsFieldsMixin,
    LocationMixin,
    OwnershipFieldsMixin,
    ZebraLabelFieldsMixin,
)
from common.models import DocFileMixin
from compliance.models import ZkbsCellLine

CELL_LINE_DOC_TYPE_CHOICES = (
    ("virus", "Virus test"),
    ("mycoplasma", "Mycoplasma test"),
    ("fingerprint", "Fingerprinting"),
    ("other", "Other"),
)


class CellLineDoc(DocFileMixin):
    class Meta:
        verbose_name = "cell line document"

    _inline_foreignkey_fieldname = "cell_line"
    _mixin_props = {
        "destination_dir": "collection/celllinedoc/",
        "file_prefix": "clDoc",
        "parent_field_name": "cell_line",
    }

    description = models.CharField(
        "doc type", max_length=255, choices=CELL_LINE_DOC_TYPE_CHOICES, blank=False
    )
    date_of_test = models.DateField("date of test", blank=False, null=True)
    cell_line = models.ForeignKey("CellLine", on_delete=models.PROTECT)


class CellLine(
    ZebraLabelFieldsMixin,
    CommonCollectionModelPropertiesMixin,
    FormZFieldsMixin,
    HistoryPlasmidsFieldsMixin,
    HistoryDocFieldMixin,
    LocationMixin,
    ApprovalFieldsMixin,
    BaseCollectionModel,
):
    class Meta:
        verbose_name = "cell line"
        verbose_name_plural = "cell lines"

    name = models.CharField("name", max_length=255, unique=True, blank=False)
    box_name = models.CharField("box", max_length=255, blank=False)
    alternative_name = models.CharField("alternative name", max_length=255, blank=True)
    parental_line_old = models.CharField(
        "parental cell line", max_length=255, blank=False
    )
    parental_line = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        verbose_name="parental line",
        blank=True,
        null=True,
    )
    organism = models.ForeignKey(
        "compliance.Species",
        verbose_name="organism",
        on_delete=models.PROTECT,
        null=True,
        blank=False,
    )
    cell_type_tissue = models.CharField("cell type/tissue", max_length=255, blank=True)
    culture_type = models.CharField("culture type", max_length=255, blank=True)
    growth_condition = models.CharField("growth conditions", max_length=255, blank=True)
    freezing_medium = models.CharField("freezing medium", max_length=255, blank=True)
    received_from = models.CharField("received from", max_length=255, blank=True)
    description_comment = models.TextField("description/comments", blank=True)
    s2_work = models.BooleanField(
        "Used for S2 work?",
        default=False,
        help_text="Check, for example, for a cell line created by lentiviral transduction",
    )

    integrated_plasmids = models.ManyToManyField(
        "Plasmid", related_name="%(class)s_integrated_plasmids", blank=True
    )
    viruses_mammalian_integrated = models.ManyToManyField(
        "VirusMammalian",
        verbose_name="Integrated mammalian viruses",
        help_text="Viruses used to create this cell line",
        related_name="%(class)s_virus_mammalian_integrated",
        blank=True,
    )
    episomal_plasmids = models.ManyToManyField(
        "Plasmid",
        related_name="%(class)s_episomal_plasmids",
        blank=True,
        through="CellLineEpisomalPlasmid",
    )
    zkbs_cell_line = models.ForeignKey(
        "compliance.ZkbsCellLine",
        verbose_name="ZKBS database cell line",
        on_delete=models.PROTECT,
        null=True,
        blank=False,
        help_text='If not applicable, choose none. <a href="/compliance/zkbscellline/" '
        'target="_blank">View all</a>',
    )

    history_cassette_plasmids = None
    history_all_plasmids_in_stocked_strain = None
    history_viruses_mammalian_integrated = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="viruses - mammalian (integrated)",
        blank=True,
        null=True,
        default=list,
    )
    history_viruses_transient = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="viruses (transient)",
        blank=True,
        null=True,
        default=list,
    )

    # Static properties
    _model_abbreviation = "cl"
    _show_formz = True
    _show_in_frontend = True
    _is_guarded_model = True
    _related_name_base = "cellline"
    _representation_field = "name"
    _list_display_links = ["id"]
    _search_fields = [
        "id",
        "name",
    ]
    _list_display_frozen = _search_fields
    _list_display = ["box_name", "created_by", "approval_formatted"]
    _export_field_names = [
        "id",
        "name",
        "box_name",
        "alternative_name",
        "parental_line",
        "organism_name_custom_field",
        "cell_type_tissue",
        "culture_type",
        "growth_condition",
        "freezing_medium",
        "received_from",
        "description_comment",
        "integrated_plasmids",
        "created_date_time",
        "created_by",
        "locations",
    ]
    _export_custom_fields = {
        "fields": {"organism_name_custom_field": Field(column_name="Organism name")},
        "dehydrate_methods": {
            "organism_name_custom_field": lambda obj: str(obj.organism)
        },
    }
    _show_plasmids_in_model = True
    _autocomplete_fields = [
        "parental_line",
        "integrated_plasmids",
        "viruses_mammalian_integrated",
        "compliance_projects",
        "zkbs_cell_line",
        "compliance_gentech_methods",
        "sequence_features",
    ]
    _obj_specific_fields = [
        "name",
        "box_name",
        "alternative_name",
        "parental_line",
        "organism",
        "cell_type_tissue",
        "culture_type",
        "growth_condition",
        "freezing_medium",
        "received_from",
        "integrated_plasmids",
        "viruses_mammalian_integrated",
        "description_comment",
        "s2_work",
        "compliance_projects",
        "compliance_risk_group",
        "zkbs_cell_line",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ]
    _obj_unmodifiable_fields = [
        "created_date_time",
        "created_approval_by_pi",
        "last_changed_date_time",
        "last_changed_approval_by_pi",
        "created_by",
    ]
    _add_view_fieldsets = [
        [
            None,
            {"fields": _obj_specific_fields[:14]},
        ],
        [
            "GMO REGISTER",
            {"classes": tuple(), "fields": _obj_specific_fields[14:]},
        ],
    ]
    _change_view_fieldsets = [
        [
            None,
            {"fields": _obj_specific_fields[:14] + _obj_unmodifiable_fields},
        ],
        [
            "GMO REGISTER",
            {"classes": (("collapse",)), "fields": _obj_specific_fields[14:]},
        ],
    ]
    _history_array_fields = {
        "history_integrated_plasmids": "collection.Plasmid",
        "history_episomal_plasmids": "collection.Plasmid",
        "history_compliance_projects": "forms.FormZProject",
        "history_compliance_gentech_methods": "compliance.GenTechMethod",
        "history_sequence_features": "compliance.SequenceFeature",
        "history_documents": "collection.CellLineDoc",
        "history_locations": "collection.LocationItem",
        "history_viruses_mammalian_integrated": "collection.VirusMammalian",
        "history_viruses_transient": "collection.CellLineVirusTransient",
    }
    _history_view_ignore_fields = (
        ApprovalFieldsMixin._history_view_ignore_fields
        + BaseCollectionModel._history_view_ignore_fields
    )
    _bioagent_register_entry_fields = [
        "agent_category",
        "infectious",
        "sensitizing",
        "toxic",
        "risk_group",
    ]
    _bioagent_register_entry_default_category = "established_human"

    # Methods
    def __str__(self):
        return f"{self.id} - {self.name}"

    @property
    def all_instock_plasmids(self):
        all_plasmids = self.integrated_plasmids.all().distinct().order_by("id")
        return all_plasmids

    @property
    def all_transient_episomal_plasmids(self):
        all_plasmids = (
            self.celllineepisomalplasmid_set.filter(s2_work_episomal_plasmid=False)
            .distinct()
            .order_by("plasmid__id")
        )
        return all_plasmids

    @property
    def all_plasmids_with_maps(self):
        return (
            (self.integrated_plasmids.all() | self.episomal_plasmids.all())
            .distinct()
            .exclude(map_dna="")
            .order_by("id")
        )

    @property
    def all_sequence_features(self):
        elements = super().all_sequence_features
        for pl in self.all_instock_plasmids:
            elements = elements | pl.sequence_features.all()
        for virus in self.all_instock_viruses:
            elements = elements | virus.sequence_features.all()
        return elements.distinct().order_by("name")

    @property
    def plasmids_in_model(self):
        return self.all_instock_plasmids.order_by("id").values_list("id", flat=True)

    @property
    def compliance_species(self):
        species = self.organism
        species.risk_group = self.compliance_risk_group
        return species

    @property
    def compliance_s2_plasmids(self):
        return (
            self.celllineepisomalplasmid_set.filter(s2_work_episomal_plasmid=True)
            .distinct()
            .order_by("id")
        )

    @property
    def compliance_transfected(self):
        return True

    @property
    def compliance_virus_packaging_cell_line(self):
        try:
            virus_packaging_cell_line = ZkbsCellLine.objects.filter(
                name__iexact="293T (HEK 293T)"
            ).order_by("id")[0]
        except Exception:
            virus_packaging_cell_line = ZkbsCellLine(name="293T (HEK 293T)")

        return virus_packaging_cell_line

    @property
    def zebra_n0jtt_label_content(self):
        labels = super().zebra_n0jtt_label_content
        labels[2] = "Passage:"
        return labels

    @property
    def all_instock_viruses(self):
        return self.viruses_mammalian_integrated.all()


class CellLineEpisomalPlasmid(GetNameBioagentRegisterRelatedMixin, models.Model):
    _inline_foreignkey_fieldname = "cell_line"

    class Meta:
        verbose_name = "cell line + Episomal plasmid"
        verbose_name_plural = "cell lines + Episomal plasmid"

    cell_line = models.ForeignKey("CellLine", on_delete=models.PROTECT)
    plasmid = models.ForeignKey(
        "Plasmid", verbose_name="Plasmid", on_delete=models.PROTECT
    )
    compliance_projects = models.ManyToManyField(
        "compliance.Project", related_name="%(class)s_projects", blank=True
    )
    s2_work_episomal_plasmid = models.BooleanField(
        "Used for S2 work?",
        help_text="Check, for example, for lentiviral packaging plasmids",
        default=False,
    )
    created_date = models.DateField("created", blank=False, null=True)
    destroyed_date = models.DateField("destroyed", blank=True, null=True)

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        # If destroyed date not present and plasmid not in stocked strain, automatically set destroyed date
        if not self.destroyed_date and self.created_date:
            if self.s2_work_episomal_plasmid:
                self.destroyed_date = self.created_date + timedelta(days=2)
            else:
                self.destroyed_date = self.created_date + timedelta(
                    days=random.randint(7, 28)
                )

        super().save(force_insert, force_update, using, update_fields)

    def is_highlighted(self):
        return self.s2_work_episomal_plasmid

    @property
    def _parent_obj(self):
        return self.cell_line

    @property
    def _child_obj(self):
        return self.plasmid


class CellLineVirusTransient(
    GetNameBioagentRegisterRelatedMixin, OwnershipFieldsMixin, models.Model
):
    _inline_foreignkey_fieldname = "cell_line"
    _history_use_through_model_id = True

    cell_line = models.ForeignKey(
        "CellLine", related_name="viruses_transient", on_delete=models.PROTECT
    )

    virus_mammalian = models.ForeignKey(
        "VirusMammalian",
        verbose_name="Mammalian virus",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )
    virus_insect = models.ForeignKey(
        "VirusInsect",
        verbose_name="Insect virus",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )

    compliance_projects = models.ManyToManyField(
        "compliance.Project", related_name="%(class)s_projects", blank=False
    )
    created_date = models.DateField("created", blank=False, null=True)
    destroyed_date = models.DateField("destroyed", blank=True, null=True)
    history = HistoricalRecords(m2m_fields=[compliance_projects])

    class Meta:
        verbose_name = "Cell line + Transient virus"
        verbose_name_plural = "Cell lines + Transient virus"
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(virus_mammalian__isnull=False, virus_insect__isnull=True)
                    | models.Q(virus_mammalian__isnull=True, virus_insect__isnull=False)
                ),
                name="mammalian_or_insect_virus_not_both",
                violation_error_message="Choose either a mammalian or an insect virus, not both.",
            )
        ]

    def __str__(self):
        return f"{self.virus} ({self.virus_type}), {self.created_date}"

    @property
    def virus(self):
        return self.virus_mammalian or self.virus_insect

    @property
    def virus_type(self):
        if virus := self.virus:
            return virus.get_typ_e_display()
        return None

    @property
    def _parent_obj(self):
        return self.cell_line

    @property
    def _child_obj(self):
        return self.virus
