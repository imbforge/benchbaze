from django.contrib.admin.templatetags.admin_list import display_for_value
from django.contrib.contenttypes.fields import GenericForeignKey
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from import_export.fields import Field

from common.actions import export_action_tsv, export_action_xlsx
from common.filters import ContentTypeFilter
from common.models import HistoryFieldMixin

from .filters import (
    BiologicalAgentCreatedDateFilter,
    InfectiousStatusFilter,
)


class BiologicalAgentRegisterEntry(HistoryFieldMixin, models.Model):
    TRUE_FALSE_CHOICES = (
        (True, "Yes"),
        (False, "No"),
    )

    class InfectiousStatus(models.TextChoices):
        DEFAULT = "", "--------"
        YES = "+", "Positive"
        NO = "-", "Negative"
        UNKNOWN = "?", "Unknown"

    class RiskGroup(models.TextChoices):
        RG1 = "1", "1"
        RG1T2 = "1, t2", "1, t2"
        RG2 = "2", "2"
        RG3 = "3", "3"
        RG3STAR = (
            "3**",
            "3**",
        )
        RG4 = "4", "4"

    class AgentCategory(models.TextChoices):
        MICROORGANISM = "microorganism", "Microorganism"
        PRIMARY_HUMAN = (
            "primary_human",
            "Primary human material/cell line",
        )
        ESTABLISHED_HUMAN = "established_human", "Established human cell line"
        ANIMAL_PLANT = (
            "animal_plant",
            "Animal/Plant or derived material/cell line",
        )
        TSE = (
            "tse",
            "TSE-associated or related agent",
        )

    content_type = models.ForeignKey(
        "contenttypes.ContentType", on_delete=models.PROTECT
    )
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey()

    agent_category = models.CharField(
        "agent category",
        help_text="TSE-asscociated or related agents include recombinant proteins/expressed genes.",
        choices=AgentCategory.choices,
        max_length=20,
        blank=False,
    )
    sensitizing = models.BooleanField(
        "is it sensitizing?",
        help_text="Does it increase sensitivity of immune system to foreign substances? Includes recombinant proteins/expressed genes.",
        default=False,
        blank=False,
        null=True,
        choices=TRUE_FALSE_CHOICES,
    )
    toxic = models.BooleanField(
        "is it toxic?",
        help_text="Does it cause damage to organs or tissues? Includes recombinant proteins/expressed genes.",
        default=False,
        blank=False,
        null=True,
        choices=TRUE_FALSE_CHOICES,
    )
    infectious = models.CharField(
        "Infection status (HBV, HCV, HIV)",
        help_text="If Positive or Unknown, choose risk group 2.",
        max_length=5,
        default="",
        blank=False,
        choices=InfectiousStatus.choices,
    )
    risk_group = models.CharField(
        "risk group", choices=RiskGroup.choices, max_length=20, blank=False
    )

    created_date_time = models.DateTimeField("created", auto_now_add=True, null=True)
    last_changed_date_time = models.DateTimeField(
        "last changed", auto_now=True, null=True
    )

    class Meta:
        verbose_name = "biological agent register entry"
        verbose_name_plural = "biological agent register entries"
        ordering = ["-created_date_time"]
        indexes = [
            models.Index(fields=["content_type", "object_id"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["content_type", "object_id"],
                name="unique_biological_agent_register_entries_per_object",
            )
        ]

    # Static properties
    _show_in_frontend = False
    _backup = True
    _representation_field = "__str__"
    _list_display_links = None
    _search_fields = ["id"]
    _list_display_frozen = []
    _list_display = [
        "content_object_formatted_link",
        "parent_species_formatted",
        "agent_category",
        "infectious_formatted",
        "sensitizing_formatted",
        "toxic_formatted",
        "risk_group",
    ]
    _obj_specific_fields = [
        "agent_category",
        "infectious",
        "sensitizing",
        "toxic",
        "risk_group",
    ]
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
        "agent_category",
        InfectiousStatusFilter,
        "sensitizing",
        "toxic",
        "risk_group",
        BiologicalAgentCreatedDateFilter,
    ]
    _actions = [export_action_xlsx, export_action_tsv]
    _export_field_names = [
        "content_object_custom_field",
        "parent_species_custom_field",
        "agent_category_custom_field",
        "infectious_custom_field",
        "sensitizing_custom_field",
        "toxic_custom_field",
        "risk_group",
        "created_date_time",
    ]
    _export_custom_fields = {
        "fields": {
            "content_object_custom_field": Field(column_name="Agent"),
            "parent_species_custom_field": Field(column_name="Species"),
            "agent_category_custom_field": Field(column_name="Agent Category"),
            "infectious_custom_field": Field(column_name="Infectious"),
            "sensitizing_custom_field": Field(column_name="Sensitizing"),
            "toxic_custom_field": Field(column_name="Toxic"),
        },
        "dehydrate_methods": {
            "content_object_custom_field": lambda obj: (
                obj.content_object_formatted_text()
            ),
            "parent_species_custom_field": lambda obj: (
                obj.parent_species if hasattr(obj, "parent_species") else ""
            ),
            "agent_category_custom_field": lambda obj: obj.get_agent_category_display(),
            "infectious_custom_field": lambda obj: (
                obj.get_infectious_display() if obj.infectious else ""
            ),
            "sensitizing_custom_field": lambda obj: obj.get_sensitizing_display(),
            "toxic_custom_field": lambda obj: obj.get_toxic_display(),
        },
    }

    def __str__(self):
        return f"BioAgentReg Entry {self.pk}"

    def clean(self):
        super().clean()

        # Validate that the content_object exists
        if self.content_type_id and self.object_id:
            try:
                # Accessing content_object executes a DB lookup; if missing, it returns None
                if self.content_object is None:
                    raise ValidationError(
                        {"object_id": "The referenced object does not exist."}
                    )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"object_id": "The referenced object does not exist."}
                )

        if (
            self.infectious == self.InfectiousStatus.UNKNOWN
            or self.infectious == self.InfectiousStatus.YES
        ) and self.risk_group in [
            self.RiskGroup.RG1,
            self.RiskGroup.RG1T2,
        ]:
            raise ValidationError(
                {
                    "risk_group": "Risk group must be > 1 if the agent is infectious or of unknown infectious status."
                }
            )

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

    content_object_formatted_text.short_description = "Agent"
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

    content_object_formatted_link.short_description = "Agent"
    content_object_formatted_link.field_type = "ForeignKey"

    def infectious_formatted(self):
        if self.infectious == self.InfectiousStatus.YES:
            return display_for_value(True, "Yes", boolean=True)

        if self.infectious == self.InfectiousStatus.NO:
            return display_for_value(False, "No", boolean=True)

        if self.infectious == self.InfectiousStatus.UNKNOWN:
            return display_for_value(None, "Unknown", boolean=True)

        return ""

    infectious_formatted.short_description = "Infectious (HBV, HCV, HIV)?"
    infectious_formatted.field_type = infectious.get_internal_type()
    infectious_formatted.admin_order_field = infectious.get_attname()

    def sensitizing_formatted(self):
        if self.sensitizing is True:
            return display_for_value(True, "-", boolean=True)

        if self.sensitizing is False:
            return display_for_value(False, "-", boolean=True)

        return "-"

    sensitizing_formatted.short_description = "Sensitizing?"
    sensitizing_formatted.field_type = sensitizing.get_internal_type()
    sensitizing_formatted.admin_order_field = sensitizing.get_attname()

    def toxic_formatted(self):
        if self.toxic is True:
            return display_for_value(True, "-", boolean=True)

        if self.toxic is False:
            return display_for_value(False, "-", boolean=True)

        return "-"

    toxic_formatted.short_description = "Toxic?"
    toxic_formatted.field_type = toxic.get_internal_type()
    toxic_formatted.admin_order_field = toxic.get_attname()
