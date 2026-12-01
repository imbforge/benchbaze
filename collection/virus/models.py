from django.contrib.postgres.fields import ArrayField
from django.db import models
from import_export.fields import Field

from collection.shared.models import (
    ApprovalFieldsMixin,
    BaseCollectionModel,
    CommonCollectionModelPropertiesMixin,
    FormZFieldsMixin,
    HistoryDocFieldMixin,
    LocationMixin,
)
from common.models import DocFileMixin
from compliance.models import Species

# Static properties
VIRUS_BASE_LIST_DISPLAY = [
    "typ_e",
    "resistance",
    "created_by",
    "approval_formatted",
]
VIRUS_BASE_EXPORT_FIELD_NAMES = [
    "id",
    "name",
    "type_custom_field",
    "resistance",
    "us_e",
    "helper_plasmids",
    "helper_cellline",
    "construction",
    "note",
    "locations",
    "created_date_time",
    "created_by",
    "locations",
]
VIRUS_BASE_AUTOCOMPLETE_FIELDS = [
    "compliance_projects",
    "sequence_features",
    "helper_plasmids",
    "helper_cellline",
    "compliance_gentech_methods",
]
VIRUS_BASE_SPECIFIC_FIELDS = [
    "name",
    "typ_e",
    "type_other",
    "resistance",
    "us_e",
    "helper_plasmids",
    "helper_cellline",
    "construction",
    "note",
    "compliance_projects",
    "compliance_risk_group",
    "compliance_gentech_methods",
    "sequence_features",
    "destroyed_date",
]
VIRUS_BASE_HISTORY_ARRAY_FIELDS = {
    "history_compliance_projects": "compliance.Project",
    "history_compliance_gentech_methods": "compliance.GenTechMethod",
    "history_sequence_features": "compliance.SequenceFeature",
    "history_helper_plasmids": "collection.Plasmid",
    "history_locations": "collection.LocationItem",
}
VIRUS_BASE_UNMODIFIABLE_FIELDS = [
    "created_date_time",
    "created_approval_by_pi",
    "last_changed_date_time",
    "last_changed_approval_by_pi",
    "created_by",
]


class VirusBase(
    CommonCollectionModelPropertiesMixin,
    HistoryDocFieldMixin,
    FormZFieldsMixin,
    LocationMixin,
    ApprovalFieldsMixin,
    BaseCollectionModel,
):
    class Meta:
        abstract = True

    # Fields
    name = models.CharField("name", max_length=255, blank=False, unique=True)
    typ_e = models.CharField(
        "type",
        max_length=15,
        blank=False,
    )
    type_other = models.CharField(
        "Other type",
        max_length=255,
        blank=True,
        help_text="If virus type is not in the list above, specify it here",
    )
    helper_cellline = models.ForeignKey(
        "CellLine",
        verbose_name="helper cell line",
        help_text="The cell line used to produce the virus",
        on_delete=models.PROTECT,
        related_name="%(class)s_helper_cellline",
        blank=True,
        null=True,
    )
    resistance = models.CharField("resistance", max_length=255, blank=True)
    us_e = models.CharField("use", max_length=255, blank=True)
    helper_plasmids = models.ManyToManyField(
        "Plasmid",
        verbose_name="helper plasmids",
        help_text="Add both helper/packaging and specific plasmids",
        related_name="%(class)s_helper_plasmids",
        blank=True,
    )
    construction = models.TextField("construction", blank=True)
    note = models.CharField("note", max_length=255, blank=True)

    history_helper_plasmids = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="plasmids",
        blank=True,
        null=True,
        default=list,
    )

    # Static properties
    _is_guarded_model = True
    _history_view_ignore_fields = (
        ApprovalFieldsMixin._history_view_ignore_fields
        + BaseCollectionModel._history_view_ignore_fields
    )
    _representation_field = "name"
    _list_display_links = ["id"]
    _search_fields = [
        "id",
        "name",
    ]
    _list_display_frozen = _search_fields
    _export_custom_fields = {
        "fields": {
            "type_custom_field": Field(column_name="Type"),
        },
        "dehydrate_methods": {
            "type_custom_field": lambda obj: obj.get_type(),
        },
    }
    _bioagent_register_entry_fields = [
        "agent_category",
        "infectious",
        "sensitizing",
        "toxic",
        "risk_group",
    ]
    _bioagent_register_entry_default_category = "established_human"

    def __str__(self):
        return f"{self.id} - {self.name} ({self.get_typ_e_display() if self.typ_e != 'other' else self.type_other})"

    def get_type(self):
        """Returns the type of the virus, either from the typ_e field or the type_other field if typ_e is 'other'"""
        return self.get_typ_e_display() if self.typ_e != "other" else self.type_other

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        self.name = self.name.strip()

        super().save(force_insert, force_update, using, update_fields)

    @property
    def all_instock_plasmids(self):
        """Returns all helper plasmids that have been used to create the organism"""
        return self.helper_plasmids.all().distinct().order_by("id")

    @property
    def all_sequence_features(self):
        """Returns all features in a virus"""

        elements = self.sequence_features.all()
        all_plasmids = self.helper_plasmids.all()
        for pl in all_plasmids:
            elements = elements | pl.sequence_features.all()

        if self.helper_cellline:
            elements = (
                elements.distinct()
                | self.helper_cellline.all_sequence_features.all().distinct()
            )

        return elements.distinct().order_by("name")

    @property
    def compliance_species(self):
        if self.helper_cellline:
            species = self.helper_cellline.organism
            species.virus_helper = self.helper_cellline
        else:
            species = Species(
                common_name=self.get_type(), risk_group=self.compliance_risk_group
            )

        return species

    def clean_field_typ_e(self):
        errors = {}

        if self.typ_e == "other" and not self.type_other:
            errors["type_other"] = ["This field must be filled when type is 'Other'"]

        if self.typ_e != "other" and self.type_other:
            errors["type_other"] = [
                "This field should be filled only when type is 'Other'"
            ]

        if self.typ_e != "other" and not self.helper_cellline:
            errors["helper_cellline"] = [
                "A helper cell line must be set if type is not 'Other'"
            ]

        # We check for helper_plasmids in form because of the M2M relation, which does not exist
        # for newly created objects

        return errors


# Virus Mammalian


class VirusMammalianDoc(DocFileMixin):
    class Meta:
        verbose_name = "virus doc - Mammalian"
        verbose_name_plural = "virus docs - Mammalian"

    _inline_foreignkey_fieldname = "virus"
    _mixin_props = {
        "destination_dir": "collection/virusmammaliandoc/",
        "file_prefix": "vmDoc",
        "parent_field_name": "virus",
    }

    virus = models.ForeignKey("VirusMammalian", on_delete=models.PROTECT)


class VirusMammalian(VirusBase):
    class Meta:
        verbose_name = "virus - Mammalian"
        verbose_name_plural = "viruses - Mammalian"

    typ_e = models.CharField(
        "type",
        choices=(
            ("lenti", "Lentivirus"),
            ("retro", "Retrovirus"),
            ("adenoassociated", "Adeno-associated virus"),
            ("other", "Other"),
        ),
        max_length=15,
        blank=False,
    )

    # Static properties
    _model_abbreviation = "vm"
    _show_in_frontend = True
    _frontend_verbose_name = "virus - Mammalian"
    _frontend_verbose_plural = "viruses - Mammalian"
    _history_array_fields = VIRUS_BASE_HISTORY_ARRAY_FIELDS.copy()
    _history_array_fields["history_documents"] = "collection.VirusMammalianDoc"
    _list_display = VIRUS_BASE_LIST_DISPLAY.copy()
    _export_field_names = VIRUS_BASE_EXPORT_FIELD_NAMES.copy()
    _autocomplete_fields = VIRUS_BASE_AUTOCOMPLETE_FIELDS.copy()
    _obj_specific_fields = VIRUS_BASE_SPECIFIC_FIELDS.copy()
    _obj_unmodifiable_fields = VIRUS_BASE_UNMODIFIABLE_FIELDS
    compliance_field_index = _obj_specific_fields.index("compliance_projects")
    _add_view_fieldsets = [
        [
            None,
            {"fields": _obj_specific_fields[:compliance_field_index]},
        ],
        [
            "GMO REGISTER",
            {
                "classes": tuple(),
                "fields": _obj_specific_fields[compliance_field_index:],
            },
        ],
    ]
    _change_view_fieldsets = [
        [
            None,
            {
                "fields": _obj_specific_fields[:compliance_field_index]
                + _obj_unmodifiable_fields
            },
        ],
        [
            "GMO REGISTER",
            {
                "classes": (("collapse",)),
                "fields": _obj_specific_fields[compliance_field_index:],
            },
        ],
    ]


# Virus insect


class VirusInsectDoc(DocFileMixin):
    class Meta:
        verbose_name = "virus doc - Insect"
        verbose_name_plural = "virus docs - Insect"

    _inline_foreignkey_fieldname = "virus"
    _mixin_props = {
        "destination_dir": "collection/virusinsectdoc/",
        "file_prefix": "viDoc",
        "parent_field_name": "virus",
    }

    virus = models.ForeignKey("VirusInsect", on_delete=models.PROTECT)


class VirusInsect(VirusBase):
    class Meta:
        verbose_name = "virus - Insect"
        verbose_name_plural = "viruses - Insect"

    # Fields
    typ_e = models.CharField(
        "type",
        choices=(("baculo", "Baculovirus"), ("other", "Other")),
        default="baculo",
        max_length=15,
        blank=False,
    )
    helper_ecolistrain = models.ForeignKey(
        "EColiStrain",
        verbose_name="helper E. coli",
        help_text="The strain used for bacmid generation",
        on_delete=models.PROTECT,
        related_name="%(class)s_helper_ecolistrain",
        blank=True,
        null=True,
    )

    # Static properties
    _model_abbreviation = "vi"
    _show_in_frontend = True
    _frontend_verbose_name = "virus - Insect"
    _frontend_verbose_plural = "viruses - Insect"
    _history_array_fields = VIRUS_BASE_HISTORY_ARRAY_FIELDS.copy()
    _history_array_fields["history_documents"] = "collection.VirusInsectDoc"
    _list_display = VIRUS_BASE_LIST_DISPLAY.copy()
    _export_field_names = VIRUS_BASE_EXPORT_FIELD_NAMES.copy()
    _autocomplete_fields = VIRUS_BASE_AUTOCOMPLETE_FIELDS.copy()
    _obj_specific_fields = VIRUS_BASE_SPECIFIC_FIELDS.copy()
    _obj_unmodifiable_fields = VIRUS_BASE_UNMODIFIABLE_FIELDS
    _autocomplete_fields.append("helper_ecolistrain")
    _obj_specific_fields.insert(
        _obj_specific_fields.index("helper_cellline"),
        "helper_ecolistrain",
    )
    _export_field_names.insert(
        _export_field_names.index("helper_cellline"),
        "helper_ecolistrain",
    )
    compliance_field_index = _obj_specific_fields.index("compliance_projects")
    _add_view_fieldsets = [
        [
            None,
            {"fields": _obj_specific_fields[:compliance_field_index]},
        ],
        [
            "GMO REGISTER",
            {
                "classes": tuple(),
                "fields": _obj_specific_fields[compliance_field_index:],
            },
        ],
    ]
    _change_view_fieldsets = [
        [
            None,
            {
                "fields": _obj_specific_fields[:compliance_field_index]
                + _obj_unmodifiable_fields
            },
        ],
        [
            "GMO REGISTER",
            {
                "classes": (("collapse",)),
                "fields": _obj_specific_fields[compliance_field_index:],
            },
        ],
    ]

    @property
    def all_sequence_features(self):
        """Returns all features in an insect virus"""

        elements = (
            super().all_sequence_features
            | self.helper_ecolistrain.all_sequence_features.all().distinct()
        )
        return elements.distinct().order_by("name")

    def clean_field_helper_ecolistrain(self):
        if self.typ_e != "other" and not self.helper_ecolistrain:
            return {
                "helper_ecolistrain": [
                    "A helper E. coli strain must be set if type is not 'Other'"
                ]
            }

        return {}
