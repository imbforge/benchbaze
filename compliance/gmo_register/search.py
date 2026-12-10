from django.db.models import Q
from djangoql.schema import DateField, DjangoQLSchema, StrField

from compliance.search import (
    ComplianceRegisterEntryChildIdField,
    ComplianceRegisterEntryParentIdField,
    ComplianceRegisterEntryParentSpeciesField,
    ComplianceRegisterRecordTypeModelField,
)

from .models import GmoRegisterEntry

from compliance.models import Project


class GmoRegisterEntryEffectiveCreatedDateField(DateField):
    name = "organism_created_date"

    def get_lookup(self, path, operator, value):
        """Effective created date uses organism_created_date when present"""

        if operator not in ("=", "!=", ">", ">=", "<", "<="):
            raise ValueError(f"{self.name} only supports date comparisons")

        lookup_date = self.get_lookup_value(value)
        suffix, invert = self.get_operator(operator)

        # Compare explicit organism dates directly.
        explicit_lookup = f"organism_created_date{suffix}"
        explicit = Q(**{explicit_lookup: lookup_date})

        # Fall back to the register entry creation date only for entries without
        # an explicit organism_created_date.
        fallback_lookup = f"created_date_time__date{suffix}"
        fallback = Q(
            organism_created_date__isnull=True,
            **{fallback_lookup: lookup_date},
        )
        result = explicit | fallback
        return ~result if invert else result


class GmoRegisterEntryProjectField(StrField):
    name = "project"
    suggest_options = True

    def get_options(self, search):
        return Project.objects.all().values_list("short_title_english", flat=True)

    def get_lookup_name(self):
        return "projects__short_title_english"


class GmoRegisterEntryQLSchema(DjangoQLSchema):
    include = (GmoRegisterEntry,)

    def get_fields(self, model):
        """Define fields that can be searched"""
        return [
            ComplianceRegisterRecordTypeModelField(model=model),
            GmoRegisterEntryProjectField(),
            ComplianceRegisterEntryParentIdField(),
            ComplianceRegisterEntryParentSpeciesField(),
            ComplianceRegisterEntryChildIdField(),
            "risk_group",
            GmoRegisterEntryEffectiveCreatedDateField(),
            "organism_destroyed_date",
            "gentech_methods",
        ]
