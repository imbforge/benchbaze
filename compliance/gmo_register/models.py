from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html, format_html_join, mark_safe
from import_export.fields import Field
from import_export.fields import Field as ImportExportField
from simple_history.models import HistoricalRecords

from common.actions import export_action_tsv, export_action_xlsx
from common.filters import ContentTypeFilter

from .actions import formz_as_html
from .filters import (
    OrganismDestroyedDateFilter,
    OrganismEffectiveCreatedDateFilter,
)
from .utils import group_projects_by_parent

AUTH_USER_MODEL = getattr(settings, "AUTH_USER_MODEL", "auth.User")


class NucleicAcidPurity(models.Model):
    class Meta:
        verbose_name = "nuclei acid purity"
        verbose_name_plural = "nuclei acid purities"
        ordering = [
            "english_name",
        ]

    english_name = models.CharField("English name", max_length=255, blank=False)
    german_name = models.CharField("German name", max_length=255, blank=False)

    def __str__(self):
        return str(self.english_name)


class NucleicAcidRisk(models.Model):
    class Meta:
        verbose_name = "nuclei acid risk potential"
        verbose_name_plural = "nuclei acid risk potentials"
        ordering = [
            "english_name",
        ]

    english_name = models.CharField("English name", max_length=255, blank=False)
    german_name = models.CharField("German name", max_length=255, blank=False)

    def __str__(self):
        return str(self.english_name)


class GenTechMethod(models.Model):
    class Meta:
        verbose_name = "genTech method"
        verbose_name_plural = "genTech methods"
        ordering = [
            "english_name",
        ]

    english_name = models.CharField("English name", max_length=255, blank=False)
    german_name = models.CharField("German name", max_length=255, blank=False)

    def __str__(self):
        return str(self.english_name)


class Project(models.Model):
    class Meta:
        verbose_name = "project"
        verbose_name_plural = "projects"
        ordering = [
            "id",
        ]

    title = models.CharField(
        "title", help_text="<i>Titel</i>", max_length=255, blank=False
    )
    short_title = models.CharField(
        "short title", help_text="<i>Kurzer Titel</i>", max_length=255, blank=False
    )
    short_title_english = models.CharField(
        "English short title", max_length=255, blank=False
    )
    parent_project = models.ForeignKey(
        "self",
        verbose_name="parent project",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )
    safety_level = models.PositiveSmallIntegerField(
        "safety level",
        help_text="<i>Sicherheitsstufe</i>",
        choices=((1, 1), (2, 2)),
        blank=False,
        null=True,
    )
    project_leader = models.ManyToManyField(
        AUTH_USER_MODEL,
        verbose_name="project leaders",
        related_name="compliance_projects_as_project_leader",
        help_text="<i>Projektleiter</i>",
        blank=False,
    )
    deputy_project_leader = models.ManyToManyField(
        AUTH_USER_MODEL,
        verbose_name="deputy project leaders",
        related_name="compliance_projects_as_deputy_project_leader",
        help_text="<i>Stellvertretende Projektleiter</i>",
        blank=True,
    )
    objectives = models.CharField(
        "objectives of strategy",
        help_text="<i>Zielsetzung</i>",
        max_length=255,
        blank=True,
    )
    description = models.TextField(
        "Description of strategy/performance",
        help_text="Techniques, organisms, plasmids, etc. "
        "<i>Beschreibung der Durchführung</i>",
        blank=True,
    )
    donor_organims = models.CharField(
        "donor organisms",
        help_text="Used organisms, their risk group and safety-relevant properties. "
        "<i>Verwendete Spenderorganismen</i>",
        max_length=255,
        blank=True,
    )
    potential_risk_nuc_acid = models.TextField(
        "potential risks of transferred nucleic acids",
        help_text="Include safety-relevant properties. "
        "<i>Gefährdungspotentiale der übertragenen Nukleinsäuren</i>",
        blank=True,
    )
    vectors = models.TextField(
        "Vectors", help_text="Include safety-relevant properties", blank=True
    )
    recipient_organisms = models.CharField(
        "recipient organisms",
        help_text="Include risk groups and safety-relevant properties. "
        "<i>Verwendete Empfängerorganismen</i>",
        max_length=255,
        blank=True,
    )
    generated_gmo = models.TextField(
        "generated GMOs",
        help_text="Include risk groups and safety-relevant properties. "
        "<i>Erzeugte GVO</i>",
        blank=True,
    )
    hazard_activity = models.TextField(
        "hazard-relevant characteristics of activity",
        help_text="<i>Gefährdungsrelevante Merkmale der Tätigkeit</i>",
        blank=True,
    )
    hazards_employee = models.TextField(
        "severity and likelihood of hazards to employees and/or the environment",
        help_text="<i>Schwere und Wahrscheinlichkeit einer Gefährdung der "
        "Mitarbeiter und/oder der Umwelt</i>",
        blank=True,
    )
    beginning_work_date = models.DateField(
        "beginning of work",
        help_text="<i>Beginn der Arbeiten</i>",
        blank=False,
        null=True,
    )
    end_work_date = models.DateField(
        "end of work", help_text="<i>Ende der Arbeiten</i>", blank=True, null=True
    )
    genetic_work_classification = models.CharField(
        "classification of genetic work",
        help_text="<i>Einstufung der gentechnischen Arbeiten</i>",
        max_length=255,
        blank=True,
    )
    users = models.ManyToManyField(
        AUTH_USER_MODEL,
        related_name="compliance_projects_as_user",
        blank=True,
        through="ProjectUser",
    )

    def __str__(self):
        return str(self.short_title_english)

    def clean(self):
        errors = {}

        if '"' in self.short_title or '"' in self.short_title_english:
            errors["short_title"] = (
                'Double air quotes (") are not allowed in this field'
            )

        if errors:
            raise ValidationError(errors)

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        # Remove any leading and trailing white spaces
        if self.short_title:
            self.short_title = self.short_title.strip()
        if self.short_title_english:
            self.short_title_english = self.short_title_english.strip()

        super().save(force_insert, force_update, using, update_fields)


class ProjectUser(models.Model):
    project = models.ForeignKey(
        "Project",
        verbose_name="project",
        related_name="project_users",
        on_delete=models.PROTECT,
    )
    user = models.ForeignKey(
        AUTH_USER_MODEL,
        verbose_name="user",
        related_name="project_users",
        on_delete=models.PROTECT,
    )
    beginning_work_date = models.DateField("beginning of work", blank=True, null=True)
    end_work_date = models.DateField("end of work", blank=True, null=True)


class ZkbsPlasmid(models.Model):
    class Meta:
        verbose_name = "ZKBS plasmid"
        verbose_name_plural = "ZKBS plasmids"
        ordering = [
            "name",
        ]

    name = models.CharField("name", max_length=255, blank=False)
    source = models.CharField("source", max_length=255, blank=False)
    purpose = models.CharField("purpose", max_length=255, blank=False)
    description = models.TextField("description", blank=True)

    def __str__(self):
        return str(self.name)


class ZkbsOncogene(models.Model):
    class Meta:
        verbose_name = "ZKBS oncogene"
        verbose_name_plural = "ZKBS oncogenes"
        ordering = [
            "name",
        ]

    name = models.CharField("name", max_length=255, blank=False)
    synonym = models.CharField("synonym", max_length=255)
    species = models.CharField("species", max_length=255, blank=False)
    risk_potential = models.CharField("risk potential", max_length=255, blank=False)
    reference = models.TextField("description")
    additional_measures = models.BooleanField("additional measures?", blank=True)

    def __str__(self):
        return str(self.name)


class ZkbsCellLine(models.Model):
    class Meta:
        verbose_name = "ZKBS cell line"
        verbose_name_plural = "ZKBS cell lines"
        ordering = [
            "name",
        ]

    name = models.CharField("name", max_length=255, blank=False)
    synonym = models.CharField("synonym", max_length=255, blank=True)
    organism = models.CharField("organism", max_length=255, blank=False)
    risk_potential = models.CharField("risk potential", max_length=255, blank=False)
    origin = models.CharField("origin", max_length=255)
    virus = models.CharField("virus", max_length=255)
    genetically_modified = models.BooleanField("genetically modified?", blank=True)

    def __str__(self):
        return str(self.name)


class Species(models.Model):
    class Meta:
        verbose_name = "species"
        verbose_name_plural = "species"
        ordering = ["latin_name", "common_name"]

    latin_name = models.CharField(
        "latin name",
        help_text="Use FULL latin name, e.g. Homo sapiens",
        max_length=255,
        blank=True,
    )
    common_name = models.CharField("common name", max_length=255, blank=True)
    risk_group = models.PositiveSmallIntegerField(
        "risk group", choices=((1, 1), (2, 2), (3, 3), (4, 4)), blank=False, null=True
    )
    show_for_cell_line = models.BooleanField(
        "show as organism in 'Cell lines'?", default=False
    )
    show_for_other_bacterium_strain = models.BooleanField(
        "show as species in 'Other bacterium strains'?", default=False
    )

    @property
    def display_name(self):
        return self.latin_name if self.latin_name else self.common_name

    @property
    def name_formatted(self):
        return (
            format_html("<i>{}</i>", self.latin_name)
            if self.latin_name
            else self.common_name
        )

    @property
    def unified_name(self):
        if self.latin_name and self.common_name:
            return f"{self.latin_name} ({self.common_name})"
        return self.latin_name or self.common_name

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        self._strip_name_fields()

        super().save(force_insert, force_update, using, update_fields)

    def _strip_name_fields(self):
        # Remove any leading and trailing white spaces from names before
        # validation or persistence.
        if self.latin_name:
            self.latin_name = self.latin_name.strip()
        if self.common_name:
            self.common_name = self.common_name.strip()

    def clean(self):
        errors = {}

        self._strip_name_fields()

        if not self.unified_name:
            errors[NON_FIELD_ERRORS] = errors.get(NON_FIELD_ERRORS, []) + [
                "You must enter either a latin name or a common name, or both"
            ]
        else:
            msg = "This name is already in use by another species"
            duplicates = set(
                Species.objects.exclude(pk=self.pk)
                .filter(
                    Q(latin_name=self.latin_name)
                    | Q(common_name=self.latin_name)
                    | Q(latin_name=self.common_name)
                    | Q(common_name=self.common_name)
                )
                .values_list("latin_name", "common_name")
            )
            duplicates = {name for pair in duplicates for name in pair if name}

            if self.latin_name and self.latin_name in duplicates:
                errors["latin_name"] = msg
            if self.common_name and self.common_name in duplicates:
                errors["common_name"] = msg

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.unified_name} - RG {self.risk_group}"
            if self.risk_group
            else self.unified_name
        )


class SequenceFeature(models.Model):
    class Meta:
        verbose_name = "sequence feature"
        verbose_name_plural = "sequence features"
        ordering = [
            "name",
        ]

    _show_in_frontend = True

    name = models.CharField(
        "name",
        max_length=255,
        help_text="This is only the name displayed in the rendered FormZ form. "
        "It is NOT used for auto-detection of features in a plasmid map, only "
        "aliases (below) are used for that. Duplicates are allowed, therefore, "
        "instead of using, for example, 'Hs EXO1', use 'EXO1'",
        blank=False,
    )
    donor_organism = models.ManyToManyField(
        Species,
        verbose_name="donor organism",
        help_text="Choose none, for artificial elements",
        blank=False,
    )
    nuc_acid_purity = models.ForeignKey(
        "NucleicAcidPurity",
        verbose_name="nucleic acid purity",
        on_delete=models.PROTECT,
        blank=False,
        null=True,
    )
    nuc_acid_risk = models.ForeignKey(
        "NucleicAcidRisk",
        verbose_name="nucleic acid risk potential",
        on_delete=models.PROTECT,
        blank=False,
        null=True,
    )
    zkbs_oncogene = models.ForeignKey(
        "ZkbsOncogene",
        verbose_name="ZKBS database oncogene",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        help_text='<a href="/compliance/zkbsoncogene/" target="_blank">View</a>',
    )
    description = models.TextField("description", blank=True)
    common_feature = models.BooleanField(
        "is this a common plasmid feature?",
        help_text="e.g. an antibiotic resistance marker or a commonly used promoter",
        default=False,
        blank=False,
    )

    _search_fields = [
        "id",
        "name",
    ]
    _api_list_fields = [
        "id",
        "name",
        "donor_species_names_formatted",
        "donor_species_risk_groups",
        "nuc_acid_risk_formatted",
    ]

    _api_item_fields = [
        "id",
        "name",
        "donor_organism",
        "nuc_acid_purity",
        "nuc_acid_risk",
        "zkbs_oncogene",
        "description",
        "common_feature",
        "donor_species_names_formatted",
        "donor_species_risk_groups",
        "donor_species_max_risk_group",
        "nuc_acid_risk_formatted",
        "nuc_acid_purity_formatted",
        "zkbs_oncogene_formatted",
    ]

    _export_field_names = (
        "id",
        "name",
        "donor_species_custom_field",
        "nuc_acid_purity_custom_field",
        "nuc_acid_risk_custom_field",
        "zkbs_oncogene_custom_field",
        "description",
        "common_feature_custom_field",
    )
    _export_custom_fields = {
        "fields": {
            "donor_species_custom_field": ImportExportField(
                column_name="Donor species"
            ),
            "nuc_acid_purity_custom_field": ImportExportField(
                column_name="Nucleic acid purity",
                attribute="nuc_acid_purity__english_name",
            ),
            "nuc_acid_risk_custom_field": ImportExportField(
                column_name="Nucleic acid risk", attribute="nuc_acid_risk__english_name"
            ),
            "zkbs_oncogene_custom_field": ImportExportField(
                column_name="ZKBS Oncogene", attribute="zkbs_oncogene__name"
            ),
            "common_feature_custom_field": ImportExportField(
                column_name="Common feature"
            ),
        },
        "dehydrate_methods": {
            "donor_species_custom_field": lambda obj: ", ".join(
                [s.display_name for s in obj.donor_organism.all()]
            ),
            "common_feature_custom_field": lambda obj: (
                "True" if obj.common_feature else "False"
            ),
        },
    }

    def __str__(self):
        return str(self.name) if self.common_feature else self._str_non_common_feature()

    def _str_non_common_feature(self):
        donor = self.donor_organism.first()
        return f"{self.name} - {donor.unified_name}" if donor else str(self.name)

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        self.name = self.name.strip()
        super().save(force_insert, force_update, using, update_fields)

    def donor_species_names_formatted(self):
        species_names = [s.name_formatted for s in self.donor_organism.all()]
        try:
            species_names.remove("none")
        except Exception:
            pass
        return mark_safe(", ".join(species_names))

    donor_species_names_formatted.use_api = True
    donor_species_names_formatted.field_type = models.CharField

    def donor_species_display_names(self):
        species_names = [s.display_name for s in self.donor_organism.all()]
        try:
            species_names.remove("none")
        except Exception:
            pass
        return ", ".join(species_names)

    def donor_species_risk_groups(self):
        species_risk_groups = []
        for species in self.donor_organism.all():
            if species.risk_group:
                species_risk_groups.append(species.risk_group)

        return ", ".join([str(i) for i in species_risk_groups])

    donor_species_risk_groups.use_api = True
    donor_species_risk_groups.field_type = models.CharField

    def donor_species_max_risk_group(self):
        species_risk_groups = [0]
        for species in self.donor_organism.all():
            if species.risk_group:
                species_risk_groups.append(species.risk_group)

        return max(species_risk_groups)

    donor_species_max_risk_group.use_api = True
    donor_species_max_risk_group.field_type = models.IntegerField

    def get_admin_change_url(self):
        return reverse("admin:compliance_sequencefeature_change", args=[self.id])

    def nuc_acid_risk_formatted(self):
        return self.nuc_acid_risk.english_name if self.nuc_acid_risk else ""

    nuc_acid_risk_formatted.use_api = True
    nuc_acid_risk_formatted.field_type = models.CharField

    def zkbs_oncogene_formatted(self):
        return self.zkbs_oncogene.name if self.zkbs_oncogene else ""

    zkbs_oncogene_formatted.use_api = True
    zkbs_oncogene_formatted.field_type = models.CharField

    def nuc_acid_purity_formatted(self):
        return self.nuc_acid_purity.english_name if self.nuc_acid_purity else ""

    nuc_acid_purity_formatted.use_api = True
    nuc_acid_purity_formatted.field_type = models.CharField


class SequenceFeatureAlias(models.Model):
    class Meta:
        verbose_name = "sequence feature alias"
        verbose_name_plural = "sequence feature aliases"
        ordering = [
            "label",
        ]

    label = models.CharField("alias", max_length=255, blank=True, unique=True)
    sequence_feature = models.ForeignKey(
        "SequenceFeature", on_delete=models.PROTECT, related_name="alias"
    )

    def __str__(self):
        return str(self.label)

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        self.label = self.label.strip()
        super().save(force_insert, force_update, using, update_fields)


class Header(models.Model):
    class Meta:
        verbose_name = "header"
        verbose_name_plural = "headers"

    operator = models.CharField(
        "operator", max_length=255, help_text="Name des Betreibers", blank=False
    )
    address = models.TextField(
        "address of bioengineering facility",
        help_text="Anschrift der gentechnischen Anlage",
        blank=False,
    )
    name_biosafety_officer = models.CharField(
        "name of the biosafety officer",
        max_length=255,
        help_text="Name des Beauftragten für die Biologische Sicherheit",
        blank=False,
    )

    s1_approval_file_num = models.CharField(
        "file number for S1 approval",
        max_length=255,
        help_text="e.g. 21-29,8 B 56.01; TgbNr.: 8/29,0/11/36",
        blank=False,
    )
    s1_approval_date = models.DateField("S1 approval date", blank=False, null=True)
    s2_approval_file_num = models.CharField(
        "file number for S2 approval",
        max_length=255,
        help_text="e.g. 29,8 B 56.02:21; TgbNr.: 8/29,0/13/46",
        blank=False,
    )
    s2_approval_date = models.DateField("S2 approval date", blank=False, null=True)

    def __str__(self):
        return str(self.operator)


def export_formz_tsv(modeladmin, request, queryset):
    """Export selected objects as TSV"""
    return export_action_tsv(modeladmin, request, queryset)


export_formz_tsv.short_description = "Formblatt Z to TSV"


def export_formz_xlsx(modeladmin, request, queryset):
    """Export selected objects as XLSX"""
    return export_action_xlsx(modeladmin, request, queryset)


export_formz_xlsx.short_description = "Formblatt Z to XLSX"


class GmoRegisterEntry(models.Model):
    content_type = models.ForeignKey(
        "contenttypes.ContentType", on_delete=models.PROTECT
    )
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey()

    projects = models.ManyToManyField(
        "compliance.Project",
        verbose_name="projects",
        related_name="gmo_register_entries",
        blank=False,
    )
    risk_group = models.PositiveSmallIntegerField(
        "risk group", choices=((1, 1), (2, 2)), blank=False, null=True
    )
    gentech_methods = models.ManyToManyField(
        "compliance.GenTechMethod",
        verbose_name="genTech methods",
        help_text="The genetic method(s) used to create this record",
        related_name="gmo_register_entries",
        blank=True,
    )
    zkbs_plasmid = models.ForeignKey(
        "compliance.ZkbsPlasmid",
        verbose_name="ZKBS database plasmid",
        on_delete=models.PROTECT,
        blank=False,
        null=True,
        help_text="The backbone of the plasmid, from the ZKBS database. If not applicable, "
        'choose none. <a href="/compliance/zkbsplasmid/" target="_blank">View all</a>',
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
    ecoli_strains = models.ManyToManyField(
        "collection.EColiStrain",
        verbose_name="e. coli strains",
        related_name="gmo_register_entries",
        blank=False,
    )
    sequence_features = models.ManyToManyField(
        "compliance.SequenceFeature",
        verbose_name="sequence features",
        help_text="Use for features not present in the chosen plasmid(s), if any. "
        "Searching against the aliases of a feature is case-sensitive. "
        '<a href="/compliance/sequencefeature/" target="_blank">View all/Change</a>',
        related_name="gmo_register_entries",
        blank=True,
    )
    organism_created_date = models.DateField("organism created", blank=True, null=True)
    organism_destroyed_date = models.DateField(
        "organism destroyed", blank=True, null=True
    )

    # History fields
    history_projects = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="compliance projects",
        blank=True,
        null=True,
        default=list,
    )
    history_gentech_methods = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="genTech methods",
        blank=True,
        null=True,
        default=list,
    )
    history_ecoli_strains = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="e. coli strains",
        blank=True,
        null=True,
        default=list,
    )
    history_sequence_features = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="sequence features",
        blank=True,
        null=True,
        default=list,
    )

    # To keep track of record creation/change history
    created_date_time = models.DateTimeField("created", auto_now_add=True, null=True)
    last_changed_date_time = models.DateTimeField(
        "last changed", auto_now=True, null=True
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = "GMO register entry"
        verbose_name_plural = "GMO register entries"
        ordering = ["-created_date_time"]
        indexes = [
            models.Index(fields=["content_type", "object_id"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["content_type", "object_id"],
                name="unique_gmo_register_entries_per_object",
            )
        ]

    # Static properties
    _show_in_frontend = False
    _backup = True
    _representation_field = "__str__"
    _list_display_links = ["formz_link_formatted"]
    _search_fields = ["id"]
    _list_display_frozen = []
    _list_display = _list_display_frozen + [
        "content_object_formatted_link",
        "parent_species_formatted",
        "genotype_formatted",
        "projects_formatted",
        "risk_group_formatted",
        "organism_effective_created_date_formatted",
        "organism_destroyed_date_formatted",
        "approval_formatted",
        "formz_link_formatted",
    ]
    _obj_specific_fields = []
    _obj_unmodifiable_fields = [
        "created_date_time",
        "last_changed_date_time",
    ]
    _add_view_fieldsets = [
        "content_type",
        "object_id",
    ] + _obj_specific_fields
    _history_view_ignore_fields = []
    _readonly_fields = _obj_specific_fields + _obj_unmodifiable_fields
    _change_view_fieldsets = _obj_specific_fields + _obj_unmodifiable_fields
    _list_filter = [
        ContentTypeFilter,
        "projects",
        "risk_group",
        OrganismEffectiveCreatedDateFilter,
        OrganismDestroyedDateFilter,
    ]
    _actions = [export_formz_xlsx, export_formz_tsv, formz_as_html]
    _export_field_names = [
        "content_object_custom_field",
        "risk_group_custom_field",
        "genotype_custom_field",
        "created_custom_field",
        "destroyed_custom_field",
        "parent_species_custom_field",
        "parent_species_risk_group_custom_field",
        "vectors_custom_field",
        "nucleic_acid_custom_field",
        "projects_custom_field",
    ]
    _export_custom_fields = {
        "fields": {
            "content_object_custom_field": Field(column_name="GVO-Bezeichnung"),
            "risk_group_custom_field": Field(column_name="GVO-RG"),
            "genotype_custom_field": Field(column_name="Genotyp"),
            "created_custom_field": Field(column_name="Erzeugt"),
            "destroyed_custom_field": Field(column_name="Entsorgt"),
            "parent_species_custom_field": Field(column_name="Empfängerorganismus"),
            "parent_species_risk_group_custom_field": Field(
                column_name="Empfängerorganismus RG"
            ),
            "vectors_custom_field": Field(column_name="Vektor/en"),
            "nucleic_acid_custom_field": Field(
                column_name="Nukleinsäure (Spender, RG, Reinheitsgrad)"
            ),
            "projects_custom_field": Field(column_name="Projekt/e"),
        },
        "dehydrate_methods": {
            "content_object_custom_field": lambda obj: (
                obj.content_object_formatted_text()
            ),
            "risk_group_custom_field": lambda obj: obj.risk_group,
            "genotype_custom_field": lambda obj: getattr(
                obj.content_object, "gmo_register_genotype", None
            ),
            "created_custom_field": lambda obj: (
                obj.organism_effective_created_date_formatted()
            ),
            "destroyed_custom_field": lambda obj: obj.organism_destroyed_date,
            "parent_species_custom_field": lambda obj: (
                getattr(obj, "parent_species", "") or ""
            ).strip(),
            "parent_species_risk_group_custom_field": lambda obj: getattr(
                getattr(obj.content_object, "gmo_register_species", None),
                "risk_group",
                "",
            ),
            "vectors_custom_field": lambda obj: ", ".join(
                [str(p.id) for p in obj.content_object.all_instock_plasmids]
            ),
            "nucleic_acid_custom_field": lambda obj: ", ".join(
                [
                    f"{f.name} ({s if (s := f.donor_species_display_names()) else 'Artifiziell'}, "
                    f"{getattr(f.nuc_acid_risk, 'german_name', '')}, "
                    f"{getattr(f.nuc_acid_purity, 'german_name', '')})"
                    for f in obj.content_object.gmo_register_sequence_features.filter(
                        common_feature=False
                    )
                ]
            ),
            "projects_custom_field": lambda obj: ", ".join(
                (
                    f"{project.title} ({', '.join(child.title for child in project.child_projects)})"
                    if project.child_projects
                    else project.title
                )
                for project in group_projects_by_parent(obj.projects.all())
            ),
        },
    }

    _history_array_fields = {
        "history_projects": "compliance.Project",
        "history_gentech_methods": "compliance.GenTechMethod",
        "history_ecoli_strains": "collection.EColiStrain",
        "history_sequence_features": "compliance.SequenceFeature",
    }

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        if not self.organism_destroyed_date and hasattr(
            self.content_object, "get_gmo_register_destroyed_date"
        ):
            destroyed_date = self.content_object.get_gmo_register_destroyed_date(
                self.organism_created_date
            )
            if destroyed_date:
                self.organism_destroyed_date = destroyed_date

        super().save(force_insert, force_update, using, update_fields)

    def pretty_name(self):
        if self.content_object is None:
            return ""
        return f"{type(self.content_object).__name__} | {self.content_object}"

    def content_object_formatted_text(self):
        if self.content_object is None:
            return ""
        formatted = getattr(
            self.content_object,
            "name_for_compliance_text",
            self.content_object,
        )
        return formatted() if callable(formatted) else formatted

    content_object_formatted_text.short_description = "GMO"
    content_object_formatted_text.field_type = "CharField"

    def content_object_formatted_link(self):
        if self.content_object is None:
            return ""
        formatted = getattr(
            self.content_object,
            "name_for_compliance_link",
            self.content_object,
        )
        return formatted() if callable(formatted) else formatted

    content_object_formatted_link.short_description = "GMO"
    content_object_formatted_link.field_type = "ForeignKey"

    def genotype_formatted(self):
        return getattr(self.content_object, "gmo_register_genotype", None)

    genotype_formatted.short_description = "Genotype"
    genotype_formatted.field_type = "CharField"

    def projects_formatted(self):
        projects = group_projects_by_parent(self.projects.all())
        titles = []
        for project in projects:
            title = format_html("<strong>{}</strong>", project.short_title_english)
            if project.child_projects:
                children = ", ".join(
                    child.short_title_english for child in project.child_projects
                )
                title = format_html("{} ({})", title, children)
            titles.append(title)
        return format_html_join(", ", "{}", ((title,) for title in titles))

    projects_formatted.short_description = "Projects"
    projects_formatted.field_type = "ManyToManyField"

    def organism_effective_created_date_formatted(self):
        return (
            self.organism_created_date
            if self.organism_created_date
            else self.created_date_time.date()
        )

    organism_effective_created_date_formatted.short_description = "Created"
    organism_effective_created_date_formatted.field_type = "DateField"

    def organism_destroyed_date_formatted(self):
        return self.organism_destroyed_date

    organism_destroyed_date_formatted.short_description = "Destroyed"
    organism_destroyed_date_formatted.field_type = "DateField"

    def risk_group_formatted(self):
        return self.risk_group

    risk_group_formatted.short_description = "RG"
    risk_group_formatted.field_type = "PositiveSmallIntegerField"

    def formz_link_formatted(self):
        return format_html(
            '<a href="{}"><nobr>FB-Z</nobr></a>',
            reverse(
                "admin:compliance_gmoregisterentry_formblattz",
                args=[self.pk],
            ),
        )

    formz_link_formatted.short_description = ""
    formz_link_formatted.field_type = "CharField"

    def get_effective_zkbs_cell_line(self):
        # If the ZKBS cell line is explicitly set, return it
        if self.zkbs_cell_line_id:
            return self.zkbs_cell_line

        # Otherwise, try to find the ZKBS cell line from the content object
        content_object = self.content_object
        if content_object is None:
            return None

        # Try to get the parent collection object or helper cell line from the content object
        parent = getattr(content_object, "parent_collection_object", None)
        if parent is None:
            parent = getattr(content_object, "helper_cellline", None)
        if parent is None:
            return None

        entry = parent.gmo_register_entry.select_related("zkbs_cell_line").first()
        return entry.zkbs_cell_line if entry else None

    def __str__(self):
        return f"GmoReg Entry {self.pk}"

    def approval_formatted(self):
        return self.content_object.approval_formatted()

    approval_formatted.short_description = "Approved"
    approval_formatted.boolean = True
    approval_formatted.field_type = "BooleanField"
