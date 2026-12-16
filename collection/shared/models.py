import base64
import os
from io import BytesIO, StringIO
from typing import ClassVar
from urllib.parse import urlencode

from Bio import SeqIO
from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models.base import ModelBase
from django.forms import ValidationError
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.text import capfirst
from django_tenants.utils import get_current_tenant

from approval.models import Approval
from collection.shared.map_dna.utils.common import (
    convert_map_dna_to_svg,
    get_map_dna_feature_names,
    get_map_dna_features_simple,
    get_map_dna_seqrecord,
)
from collection.storage.models import Location
from common.actions import export_action_tsv, export_action_xlsx
from common.models import HistoryFieldMixin, SaveWithoutHistoricalRecordMixin
from common.utilities import get_obj_admin_change_url

from .actions import create_n0jtt_zebra_label

FILE_SIZE_LIMIT_MB = getattr(settings, "FILE_SIZE_LIMIT_MB", 2)
OVE_URL = getattr(settings, "OVE_URL", "")
MEDIA_URL = settings.MEDIA_URL
AUTH_USER_MODEL = getattr(settings, "AUTH_USER_MODEL", "auth.User")
from .utilities import get_gmo_register_sequence_features


class ApprovalFieldsMixin(models.Model):
    """Common approval fields"""

    class Meta:
        abstract = True

    # Fields
    created_approval_by_pi = models.BooleanField(
        "record creation approval", default=False
    )
    last_changed_approval_by_pi = models.BooleanField(
        "record change approval", default=None, null=True
    )
    approval_by_pi_date_time = models.DateTimeField(null=True, default=None)
    approval = GenericRelation(Approval)
    approval_user = models.ForeignKey(
        AUTH_USER_MODEL,
        related_name="%(class)s_approval_user",
        on_delete=models.PROTECT,
        null=True,
    )

    # Static properties
    _history_view_ignore_fields = [
        "created_approval_by_pi",
        "last_changed_approval_by_pi",
        "approval_by_pi_date_time",
        "approval_formatted",
        "approval_user",
    ]

    def approval_formatted(self):
        """Shows whether record has been approved or not"""

        if self.last_changed_approval_by_pi is not None:
            return self.last_changed_approval_by_pi
        else:
            return self.created_approval_by_pi

    approval_formatted.short_description = "Approval"
    approval_formatted.boolean = True
    approval_formatted.field_type = "BooleanField"


class OwnershipFieldsMixin(models.Model):
    """Common ownership fields"""

    class Meta:
        abstract = True

    # Ownership Fields
    created_date_time = models.DateTimeField("created", auto_now_add=True)
    last_changed_date_time = models.DateTimeField("last changed", auto_now=True)
    created_by = models.ForeignKey(
        AUTH_USER_MODEL,
        related_name="%(class)s_createdby_user",
        on_delete=models.PROTECT,
    )

    # Static properties
    _history_view_ignore_fields = [
        "created_date_time",
        "last_changed_date_time",
    ]

    def readonly_fields(self, request):
        """Returns readonly fields based on which user is requesting the object"""

        can_change = False

        if (
            request.user == self.created_by
            or request.user.is_elevated_user
            or getattr(self, "_is_guarded_model", False)
            and request.user.has_perm(
                f"{self._meta.app_label}.change_{self._meta.model_name}", self
            )
        ):
            can_change = True

        readonly_fields = self._obj_specific_fields + self._obj_unmodifiable_fields
        if can_change:
            readonly_fields = self._obj_unmodifiable_fields

        return readonly_fields


class HistoryDocFieldMixin(models.Model):
    """Common history doc field"""

    class Meta:
        abstract = True

    # Fields
    history_documents = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="documents",
        blank=True,
        null=True,
        default=list,
    )


class HistoryPlasmidsFieldsMixin(models.Model):
    """Common history field to keep information for different
    kinds of plasmids"""

    class Meta:
        abstract = True

    # Fields
    history_integrated_plasmids = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="integrated plasmid",
        blank=True,
        null=True,
        default=list,
    )
    history_cassette_plasmids = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="cassette plasmids",
        blank=True,
        null=True,
        default=list,
    )
    history_episomal_plasmids = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="episomal plasmids",
        blank=True,
        null=True,
        default=list,
    )
    history_all_plasmids_in_stocked_strain = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="all plasmids in stocked strain",
        blank=True,
        null=True,
        default=list,
    )


class GmoRegisterMixin(models.Model):
    """Mixin for models that have a gmo register entry"""

    class Meta:
        abstract = True

    _compliance_enable = True

    gmo_register_entry = GenericRelation(
        "compliance.GmoRegisterEntry",
        verbose_name="gmo register entry",
        related_query_name="%(class)s",
    )

    # Static properties
    _actions = []
    _bioagent_register_entry_fields = [
        "agent_category",
        "sensitizing",
        "toxic",
        "risk_group",
    ]
    _gmo_register_entry_fields = [
        "projects",
        "risk_group",
        "sequence_features",
        "organism_created_date",
        "organism_destroyed_date",
    ]

    @property
    def gmo_register_species(self):
        species = None
        if storage := getattr(self, "get_model_storage", lambda: None)():
            species = storage.species
            species.risk_group = storage.species_risk_group
        return species

    @property
    def gmo_register_locations(self):
        """Returns the locations for this GMO register entry,
        either from the parent object,
        or from the locations field,
        or from the model's storage locations
        """

        parent = getattr(self, "parent_collection_object", None)
        if parent is not None:
            return parent.gmo_register_locations

        locations = getattr(self, "locations", None)
        if locations is not None:
            location_items = list(locations.select_related("location__name"))
            if location_items:
                return [item.compliance_label for item in location_items]

        get_model_locations = getattr(self.__class__, "get_model_locations", None)
        if get_model_locations is not None:
            return list(
                get_model_locations().values_list("name__name", flat=True).distinct()
            )

        return []

    @property
    def gmo_register_s2(self):
        return getattr(self, "s2_work", False) or self.gmo_register_risk_group == 2

    @property
    def gmo_register_s2_plasmids(self):
        return None

    @property
    def gmo_register_transfected(self):
        return False

    @property
    def gmo_register_virus_packaging_cell_line(self):
        return None

    @property
    def gmo_register_genotype(self):
        return getattr(self, "genotype", None)

    @property
    def gmo_register_background(self):
        return getattr(self, "background", None)

    @property
    def gmo_register_risk_group(self):
        entry = self.gmo_register_entry.first()
        return entry.risk_group if entry else None

    @property
    def gmo_register_objects(self):
        """Objects whose sequence features belong to this GMO register entry."""

        return [self]

    @property
    def gmo_register_sequence_features(self):
        """Return the sequence features for this GMO register entry."""
        return get_gmo_register_sequence_features(self.gmo_register_objects)

    @property
    def name_for_compliance_link(self):
        """Return the pretty name of the object for compliance"""
        return format_html(
            '{} [<a class="magnific-popup-iframe-{}" href="{}" target="_blank" '
            'rel="noopener noreferrer">{}</a>]',
            capfirst(self._meta.verbose_name),
            self._meta.model_name,
            get_obj_admin_change_url(self),
            self,
        )

    @property
    def name_for_compliance_text(self):
        """Return the pretty name of the object for compliance."""

        return f"{capfirst(self._meta.verbose_name)} [{self}]"

    @property
    def name_for_compliance_file(self):
        """Return a concise name for use in compliance filenames."""

        return f"{capfirst(self._meta.verbose_name)} [{self.id}]"


class InfoSheetMaxSizeMixin:
    """Clean method for models that have an info sheet"""

    def info_sheet_formatted(self):
        """Format sheet as <a> html element"""

        if self.info_sheet:
            return format_html(
                '<a class="magnific-popup-iframe-pdflink" href="{}" target="_blank" '
                'rel="noopener noreferrer">View</a>',
                self.info_sheet.url,
            )
        else:
            return ""

    info_sheet_formatted.short_description = "Approval"
    info_sheet_formatted.field_type = "FileField"
    info_sheet_formatted.short_description = "Info Sheet"

    def clean_field_info_sheet_max_size(self):
        errors = (
            super().clean_field_info_sheet_max_size()
            if hasattr(super(), "clean_field_info_sheet_max_size")
            else {}
        )
        file_size_limit = FILE_SIZE_LIMIT_MB * 1024 * 1024

        if self.info_sheet:
            # Check if file is bigger than FILE_SIZE_LIMIT_MB
            if self.info_sheet.size > file_size_limit:
                errors["info_sheet"] = errors.get("info_sheet", []) + [
                    f"File too large. Size cannot exceed {FILE_SIZE_LIMIT_MB} MB."
                ]

            # Check if file's extension is '.pdf'
            try:
                info_sheet_ext = os.path.splitext(self.info_sheet.name)[1].lower()
            except Exception:
                info_sheet_ext = None
            if info_sheet_ext is None or info_sheet_ext != ".pdf":
                errors["info_sheet"] = errors.get("info_sheet", []) + [
                    "Invalid file format. Please select a valid .pdf file"
                ]

        return errors


class NameUniqueCheckMixin:
    """Mixin for checking uniqueness of the 'name' field"""

    def clean_field_name(self):
        errors = (
            super().clean_field_name() if hasattr(super(), "clean_field_name") else {}
        )

        # Check if an object with this name already exists.
        # We exclude the current instance (self.pk) so we don't block updates
        # Use this instead of a unique constraint on the name field, as done in
        # most models, to account for initial import scenarios where duplicate
        # names exist
        duplicate_exists = (
            self.__class__.objects.filter(name=self.name).exclude(pk=self.pk).exists()
        )

        if duplicate_exists:
            errors["name"] = [
                capfirst(
                    f"{self._meta.verbose_name} with this {self._meta.get_field('name').verbose_name} already exists."
                )
            ]

        return errors


class MapFileCheckPropertiesMixin:
    """Clean method and common properties for models that have a map sheet"""

    def clean_field_map_file(self):
        errors = (
            super().clean_field_map_file()
            if hasattr(super(), "clean_field_map_file")
            else {}
        )

        file_size_limit = FILE_SIZE_LIMIT_MB * 1024 * 1024
        valid_extensions = [".dna", ".gbk", ".gb"]

        # Get the saved object from the database to compare file fields and only validate
        # if the file has changed, avoiding unnecessary validation
        saved_obj = None
        if self.pk is not None:
            saved_obj = self.__class__.objects.get(id=self.pk)

        # Check if map_dna file is changed, if so, validate the new file.
        if self.map_dna and self.map_dna.name != getattr(
            getattr(saved_obj, "map_dna", None), "name", None
        ):
            # Check if file is bigger than FILE_SIZE_LIMIT_MB
            if self.map_dna.size > file_size_limit:
                errors["map_dna"] = errors.get("map_dna", []) + [
                    f"The map is too large. Size cannot exceed {FILE_SIZE_LIMIT_MB} MB."
                ]

            # Check file extension is valid
            try:
                map_ext = os.path.splitext(self.map_dna.name)[1].lower()
            except Exception:
                map_ext = None
            if map_ext is None or map_ext not in valid_extensions:
                errors["map_dna"] = errors.get("map_dna", []) + [
                    f"Invalid file format. Allowed extensions are: {', '.join(valid_extensions)}"
                ]
            else:
                try:
                    self.map_dna.open("rb")  # Ensure file handle is open
                    # If the file extension is .dna, check if it's a valid SnapGene file
                    if map_ext == ".dna":
                        # Check if .dna file is a real SnapGene file
                        SeqIO.read(BytesIO(self.map_dna.read()), "snapgene")
                    # If it is .gbk, check if it's a valid GenBank file.
                    elif map_ext in [".gbk", ".gb"]:
                        SeqIO.read(
                            StringIO(self.map_dna.read().decode("utf-8")), "genbank"
                        )
                    else:
                        raise ValidationError("Unsupported file extension.")
                except Exception as e:
                    errors["map_dna"] = errors.get("map_dna", []) + [
                        f"Invalid file format. Please select a valid {map_ext} file. Error: {e}"
                    ]

        return errors

    @property
    def png_map_as_base64(self):
        """Returns html image element for map"""

        png_data = base64.b64encode(open(self.map_png.path, "rb").read()).decode(
            "ascii"
        )
        return str(png_data)

    @property
    def utf8_encoded_gbk(self):
        """Returns a decoded gbk plasmid map"""

        return self.map_gbk.read().decode()

    @property
    def map_dna_preview_url(self):
        """Returns the url to view the map in OVE"""

        params = {
            "file_name": self.map_dna,
            "uploads_folder": MEDIA_URL,
            "title": self.full_title,
        }

        return f"{OVE_URL}?{urlencode(params)}"

    @property
    def full_title(self):
        """Returns the full title for the map, used in OVE and as alt text for the image"""

        tenant = get_current_tenant()
        return f"{self._model_abbreviation}{tenant.lab_abbreviation_for_files}{self.__str__()}"

    def map_formatted(self):
        tenant = get_current_tenant()
        if self.map_dna:
            return mark_safe(
                f'<a class="magnific-popup-iframe-map-dna viewlink" title="Map viewer" '
                f'href="{self.map_dna_preview_url}{"&snapgene_enabled=1" if tenant.snapgene_enabled else ""}" '
                f'target="_blank" rel="noopener noreferrer"></a>'
            )
        else:
            return ""

    map_formatted.short_description = "Map"
    map_formatted.field_type = "FileField"

    # Map-related properties and methods
    def get_map_dna_seqrecord(self):
        """Returns a SeqRecord object for the map_dna file, or None if not available or invalid"""
        if not self.map_dna:
            return None
        try:
            return get_map_dna_seqrecord(self.map_dna.path)
        except Exception:
            return None

    def get_map_dna_features_simple(self):
        """Returns a list of features in the map_dna file, or an empty list if not available or invalid"""

        record = self.get_map_dna_seqrecord()
        return get_map_dna_features_simple(record)

    def get_map_dna_feature_names(self):
        """Return the names of the features in the map_dna file"""

        record = self.get_map_dna_seqrecord()
        return get_map_dna_feature_names(record)

    def convert_map_dna_to_svg(self):
        """Convert the map_dna file to svg format for display in the frontend"""

        if not self.map_dna:
            raise Exception("No map file available to convert")

        return convert_map_dna_to_svg(self.map_dna.path, self.full_title)


class CommonCollectionModelPropertiesMixin:
    _backup = True

    @property
    def all_instock_plasmids(self):
        """Returns all plasmids present in the stocked organism"""
        from django.apps import apps

        Plasmid = apps.get_model("collection", "Plasmid")
        return Plasmid.objects.none()

    @property
    def all_transient_episomal_plasmids(self):
        """Returns all transiently transformed episomal plasmids"""

        return []

    @property
    def all_plasmids_with_maps(self):
        """Returns all plasmids with a map"""
        return []

    @property
    def url_admin(self):
        """Returns the url to the admin change page for this record"""

        return get_obj_admin_change_url(self)

    @property
    def all_instock_viruses(self):
        """Returns all viruses present in the stocked organism"""

        return []


class LocationMixin(models.Model):
    class Meta:
        abstract = True

    _storage_requires_species = False

    locations = GenericRelation(
        "collection.LocationItem", related_query_name="%(class)s"
    )

    history_locations = ArrayField(
        models.PositiveIntegerField(),
        verbose_name="locations",
        blank=True,
        null=True,
        default=list,
    )

    @classmethod
    def get_model_locations(cls):
        """Returns all locations for this model class"""
        return Location.objects.filter(
            storage__collection__app_label=cls._meta.app_label,
            storage__collection__model=cls._meta.model_name,
        )

    @classmethod
    def get_model_storage(cls):
        """Returns the storage that has mandatory location for this model class"""
        content_type = ContentType.objects.get_for_model(cls)
        return getattr(content_type, "storage", None)


class ZebraLabelFieldsMixin:
    _actions = [create_n0jtt_zebra_label]

    @property
    def zebra_n0jtt_label_content(self):
        tenant = get_current_tenant()
        return [
            f"<b>{self._model_abbreviation}{tenant.lab_abbreviation_for_files}{self.id}</b>",
            self.name,
            "",
            "",
            str(self.created_by)[:17],
        ]


class AggregateVariableModelMeta(ModelBase):
    """Metaclass to aggregate variables from the class hierarchy, such as _actions.
    Must inherit from ModelBase to ensure Django's model creation process is not disrupted"""

    def __new__(mcs, name, bases, attrs):
        # Ensure that Django's ModelBase does its work first
        cls = super().__new__(mcs, name, bases, attrs)

        # The variables to collect
        vars_to_collect = ["_actions"]

        for var_name in vars_to_collect:
            # Collect the variable from the class and all its bases, starting from the
            # furthest bases (e.g. BaseCollectionModel) to the closest (the actual model
            # class), and concatenate them into a single list
            raw_collection = [
                item
                for base in reversed(cls.__mro__)
                if var_name in base.__dict__
                for item in (
                    base.__dict__[var_name]
                    if isinstance(base.__dict__[var_name], (list, tuple))
                    else [base.__dict__[var_name]]
                )
            ]

            # Use dict.fromkeys to remove duplicates while preserving the order
            setattr(cls, var_name, list(dict.fromkeys(raw_collection)))

        # If the class is abstract, don't set the fieldsets,
        # as they will be set in the concrete subclass
        if cls._meta.abstract:
            return cls

        # Set the fieldsets for the add and change views
        obj_specific_fields = cls._obj_specific_fields
        obj_unmodifiable_fields = cls._obj_unmodifiable_fields

        if "_add_view_fieldsets" not in attrs:
            cls._add_view_fieldsets = [
                [None, {"fields": obj_specific_fields.copy()}],
            ]

        if "_change_view_fieldsets" not in attrs:
            cls._change_view_fieldsets = [
                [
                    None,
                    {"fields": obj_specific_fields},
                ],
                [
                    "Metadata",
                    {
                        "fields": obj_unmodifiable_fields,
                    },
                ],
            ]

        return cls


class BaseCollectionModel(
    SaveWithoutHistoricalRecordMixin,
    OwnershipFieldsMixin,
    HistoryFieldMixin,
    models.Model,
    metaclass=AggregateVariableModelMeta,
):
    """Base model for collection models, with relevant common fields and methods"""

    class Meta:
        abstract = True

    _actions: ClassVar[list] = [export_action_xlsx, export_action_tsv]
    _is_guarded_model: bool = False
    _obj_specific_fields: ClassVar[list[str]] = []
    _obj_unmodifiable_fields: ClassVar[list[str]] = []

    def clean(self):
        """Enhanced clean method to call all methods starting with 'clean_field_'"""

        super().clean()

        errors = [
            func()
            for func_name in dir(self)
            if func_name.startswith("clean_field_")
            and callable(func := getattr(self, func_name))
        ]

        if errors:
            # Combine ValidationError instances
            combined_errors = {}
            for err in errors:
                # If err is a dict, it contains field-specific errors
                if isinstance(err, dict):
                    for field, field_errors in err.items():
                        combined_errors.setdefault(field, []).extend(field_errors)
                # If err is a list, it contains non-field errors
                elif isinstance(err, list):
                    combined_errors.setdefault("__all__", []).extend(err)

            raise ValidationError(combined_errors)

    def clean_field_name(self):
        """Strip spaces from name, not in save(), this ensures that the cleaned
        value is used in form validation and uniqueness checks.
        """
        errors = (
            super().clean_field_name() if hasattr(super(), "clean_field_name") else {}
        )

        try:
            self._meta.get_field("name")
            self.name = self.name.strip()
        except:
            pass

        return errors

    def save(
        self, force_insert=False, force_update=False, using=None, update_fields=None
    ):
        try:
            self._meta.get_field("name")
            self.name = self.name.strip()
        except:
            pass

        super().save(force_insert, force_update, using, update_fields)


class GetNameBioagentRegisterRelatedMixin:
    """Mixin for models that have a parent and child object, to get a name for compliance"""

    @property
    def name_for_compliance_link(self):
        return format_html(
            '{} [<a class="magnific-popup-iframe-{}" href="{}">{}</a>] + {} [<a class="magnific-popup-iframe-{}" '
            'href="{}" target="_blank" rel="noopener noreferrer">{}</a>]',
            capfirst(self.parent_collection_object._meta.verbose_name),
            self.parent_collection_object._meta.model_name,
            get_obj_admin_change_url(self.parent_collection_object),
            self.parent_collection_object,
            capfirst(self.child_collection_object._meta.verbose_name),
            self.child_collection_object._meta.model_name,
            get_obj_admin_change_url(self.child_collection_object),
            self.child_collection_object,
        )

    @property
    def name_for_compliance_text(self):
        """Return the pretty name of the object for compliance"""

        return (
            f"{capfirst(self.parent_collection_object._meta.verbose_name)} [{self.parent_collection_object}] + "
            + f"{capfirst(self.child_collection_object._meta.verbose_name)} [{self.child_collection_object}]"
        )

    @property
    def name_for_compliance_file(self):
        """Return a concise name for use in compliance filenames."""

        return (
            f"{capfirst(self.parent_collection_object._meta.verbose_name)} "
            f"[{self.parent_collection_object.id}] + "
            f"{capfirst(self.child_collection_object._meta.verbose_name)} "
            f"[{self.child_collection_object.id}]"
        )

    def approval_formatted(self):
        """Shows whether record has been approved or not"""

        parent = getattr(self, "parent_collection_object", None)

        if parent is None:
            return None

        return parent.approval_formatted()

    approval_formatted.short_description = "Approval"
    approval_formatted.boolean = True
    approval_formatted.field_type = "BooleanField"
