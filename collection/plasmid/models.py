import random
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django_tenants.utils import get_current_tenant
from import_export.fields import Field

from common.models import DocFileMixin, DownloadFileNameMixin

from ..shared.models import (
    ApprovalFieldsMixin,
    BaseCollectionModel,
    CommonCollectionModelPropertiesMixin,
    FormZFieldsMixin,
    GmoRegisterMixin,
    LocationMixin,
    MapFileCheckPropertiesMixin,
    ZebraLabelFieldsMixin,
)

FILE_SIZE_LIMIT_MB = getattr(settings, "FILE_SIZE_LIMIT_MB", 2)
PLASMID_STORAGE_TYPE_CHOICES = (
    ("plasmid", "Purified plasmid"),
    ("bacteria", "Bacterial stock"),
    ("both", "Both"),
)


class PlasmidDoc(DocFileMixin):
    class Meta:
        verbose_name = "plasmid document"

    _inline_foreignkey_fieldname = "plasmid"
    _mixin_props = {
        "destination_dir": "collection/plasmiddoc/",
        "file_prefix": "pDoc",
        "parent_field_name": "plasmid",
    }

    plasmid = models.ForeignKey("Plasmid", on_delete=models.PROTECT)


class Plasmid(
    ZebraLabelFieldsMixin,
    DownloadFileNameMixin,
    CommonCollectionModelPropertiesMixin,
    FormZFieldsMixin,
    GmoRegisterMixin,
    LocationMixin,
    MapFileCheckPropertiesMixin,
    ApprovalFieldsMixin,
    BaseCollectionModel,
):
    class Meta:
        verbose_name = "plasmid"
        verbose_name_plural = "plasmids"

    _model_upload_to = "collection/plasmid/"

    name = models.CharField("name", max_length=255, unique=True, blank=False)
    other_name = models.CharField("other name", max_length=255, blank=True)
    parent_vector = models.ForeignKey(
        "self",
        verbose_name="parent vector",
        related_name="%(class)s_parent_vector",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )
    old_parent_vector = models.CharField(
        "orig. parent vector field",
        help_text="Use only when strictly necessary",
        max_length=255,
        blank=True,
    )
    selection = models.CharField("selection", max_length=50, blank=False)
    us_e = models.CharField("use", max_length=255, blank=True)
    construction_feature = models.TextField("construction/features", blank=True)
    received_from = models.CharField("received from", max_length=255, blank=True)
    note = models.CharField("note", max_length=300, blank=True)
    reference = models.CharField("reference", max_length=255, blank=True)
    storage_type = models.CharField(
        "storage type",
        choices=PLASMID_STORAGE_TYPE_CHOICES,
        max_length=20,
        blank=False,
    )
    map_dna = models.FileField(
        "Map",
        help_text=f"Only GenBank (.gb, .gbk) or SnapGene (.dna) files, max. {FILE_SIZE_LIMIT_MB} MB",
        upload_to=_model_upload_to + "map_dna/",
        blank=True,
    )
    vector_zkbs = models.ForeignKey(
        "compliance.ZkbsPlasmid",
        verbose_name="ZKBS database vector",
        on_delete=models.PROTECT,
        blank=False,
        null=True,
        help_text="The backbone of the plasmid, from the ZKBS database. If not applicable, "
        'choose none. <a href="/compliance/zkbsplasmid/" target="_blank">View all</a>',
    )
    compliance_ecoli_strains = models.ManyToManyField(
        "EColiStrain",
        verbose_name="e. coli strains",
        related_name="%(class)s_ecoli_strains",
        blank=False,
    )

    history_compliance_ecoli_strains = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="e. coli strains",
        blank=True,
        null=True,
        default=list,
    )
    history_documents = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="documents",
        blank=True,
        null=True,
        default=list,
    )

    # Static properties
    _model_abbreviation = "p"
    _show_in_frontend = True
    _is_guarded_model = True
    _history_array_fields = {
        "history_compliance_projects": "compliance.Project",
        "history_compliance_gentech_methods": "compliance.GenTechMethod",
        "history_sequence_features": "compliance.SequenceFeature",
        "history_compliance_ecoli_strains": "collection.EColiStrain",
        "history_documents": "collection.PlasmidDoc",
        "history_locations": "collection.LocationItem",
    }
    _history_view_ignore_fields = (
        ApprovalFieldsMixin._history_view_ignore_fields
        + BaseCollectionModel._history_view_ignore_fields
    )
    _show_formz = True
    german_name = "Plasmid"
    _representation_field = "name"
    _list_display_links = ["id"]
    _search_fields = [
        "id",
        "name",
    ]
    _storage_requires_species = "Escherichia coli"
    _list_display_frozen = _search_fields
    _list_display = [
        "selection",
        "map_formatted",
        "created_by",
        "approval_formatted",
    ]
    _autocomplete_fields = [
        "parent_vector",
        "compliance_projects",
        "sequence_features",
        "vector_zkbs",
        "compliance_ecoli_strains",
        "compliance_gentech_methods",
    ]
    _export_field_names = [
        "id",
        "name",
        "other_name",
        "parent_vector",
        "additional_parent_vector_info_custom_field",
        "selection",
        "us_e",
        "construction_feature",
        "received_from",
        "note",
        "reference",
        "map_dna",
        "created_date_time",
        "created_by",
        "locations",
    ]
    _export_custom_fields = {
        "fields": {
            "additional_parent_vector_info_custom_field": Field(
                column_name="Extra parent vector info", attribute="old_parent_vector"
            )
        },
        "dehydrate_methods": dict(),
    }
    _clone_ignore_fields = ["map_dna", "destroyed_date"]
    _obj_unmodifiable_fields = [
        "created_date_time",
        "created_approval_by_pi",
        "last_changed_date_time",
        "last_changed_approval_by_pi",
        "created_by",
    ]
    _obj_specific_fields = [
        "name",
        "other_name",
        "parent_vector",
        "selection",
        "us_e",
        "construction_feature",
        "received_from",
        "note",
        "reference",
        "storage_type",
        "map_dna",
        "compliance_projects",
        "compliance_risk_group",
        "vector_zkbs",
        "compliance_gentech_methods",
        "sequence_features",
        "compliance_ecoli_strains",
        "destroyed_date",
    ]
    compliance_projects_idx = _obj_specific_fields.index("compliance_projects")
    _add_view_fieldsets = [
        [
            None,
            {"fields": _obj_specific_fields[:compliance_projects_idx]},
        ],
        [
            "GMO REGISTER",
            {
                "classes": tuple(),
                "fields": _obj_specific_fields[compliance_projects_idx:],
            },
        ],
    ]
    _change_view_fieldsets = [
        [
            None,
            {
                "fields": _obj_specific_fields[:compliance_projects_idx]
                + _obj_unmodifiable_fields
            },
        ],
        [
            "GMO REGISTER",
            {
                "classes": (("collapse",)),
                "fields": _obj_specific_fields[compliance_projects_idx:],
            },
        ],
    ]
    _bioagent_register_entry_default_category = "microorganism"
    _gmo_register_entry_fields = [
        "projects",
        "risk_group",
        "zkbs_plasmid",
        "ecoli_strains",
        "gentech_methods",
        "sequence_features",
        "organism_created_date",
        "organism_destroyed_date",
    ]

    # Methods
    def __str__(self):
        return f"{self.id} - {self.name}"

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        # If a plasmid is kept exclusively as a purified stock and a destroyed
        # date is not set, automatically set it
        tenant = get_current_tenant()
        if tenant.plasmid_storage_type == "plasmid" and not self.destroyed_date:
            self.destroyed_date = datetime.now().date() + timedelta(
                days=random.randint(7, 21)
            )

        super().save(force_insert, force_update, using, update_fields)

    def get_gmo_register_destroyed_date(self, organism_created_date):
        tenant = get_current_tenant()
        if tenant.plasmid_storage_type != "plasmid":
            return None

        created_date = organism_created_date or datetime.now().date()
        return created_date + timedelta(days=random.randint(7, 21))

    @property
    def all_plasmids_with_maps(self):
        if self.map_dna:
            return [self]
        else:
            return []
