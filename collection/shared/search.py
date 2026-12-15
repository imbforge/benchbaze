from django.core.exceptions import FieldDoesNotExist
from django.db.models import CharField, Q, Value
from django.db.models.functions import Coalesce, NullIf
from djangoql.schema import (
    DateTimeField,
    DjangoQLSchema,
    IntField,
    RelationField,
    StrField,
)

from collection.storage.models import Location, LocationItem
from common.search import (
    SearchFieldUserLastnameWithOptions,
    SearchFieldUserUsernameWithOptions,
    check_search_length,
)
from compliance.models import (
    Project as ComplianceProject,
)
from compliance.models import (
    SequenceFeature,
    Species,
)


class FieldType(StrField):
    name = "type"
    suggest_options = True

    def get_lookup_name(self):
        return "typ_e"

    def _field_choices(self):
        return self.model._meta.get_field("typ_e").choices


class FieldUse(StrField):
    name = "use"

    def get_lookup_name(self):
        return "us_e"


class FieldLocation(StrField):
    name = "location"

    def get_lookup_name(self):
        return "l_ocation"


class FieldApplication(StrField):
    name = "application"

    def get_lookup_name(self):
        return "a_pplication"


class FieldCreated(DateTimeField):
    name = "created_timestamp"

    def get_lookup_name(self):
        return "created_date_time"


class FieldLastChanged(DateTimeField):
    name = "last_changed_timestamp"

    def get_lookup_name(self):
        return "last_changed_date_time"


class FieldIntegratedPlasmidM2M(IntField):
    name = "integrated_plasmids_id"

    def get_lookup_name(self):
        return "integrated_plasmids__id"


class FieldCassettePlasmidM2M(IntField):
    name = "cassette_plasmids_id"

    def get_lookup_name(self):
        return "cassette_plasmids__id"


class FieldEpisomalPlasmidM2M(IntField):
    name = "episomal_plasmids_id"

    def get_lookup_name(self):
        return "episomal_plasmids__id"


class FieldComplianceProject(StrField):
    name = "compliance_projects_title"
    suggest_options = True

    def get_options(self, search):
        return ComplianceProject.objects.all().values_list("short_title", flat=True)

    def get_lookup_name(self):
        return "compliance_projects__short_title"


class FieldSpecies(StrField):
    def __init__(self, field_name, show_for_model, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = field_name
        self.show_for_model = show_for_model

    suggest_options = True
    limit_options = 20

    def get_options(self, search):
        if default_option := check_search_length(search):
            return default_option

        # Build a unified name for species search, prioritizing latin_name,
        # then common_name
        options = list(
            Species.objects.filter(**{self.show_for_model: True})
            .annotate(
                unified_name=Coalesce(
                    NullIf("latin_name", Value("")),
                    NullIf("common_name", Value("")),
                    Value(""),
                    output_field=CharField(),
                )
            )
            .filter(unified_name__icontains=search)
            .values_list("unified_name", flat=True)
            .distinct()
            .order_by("unified_name")[: self.limit_options + 1]
        )
        options = [option for option in options if option]

        if len(options) > self.limit_options:
            return options[: self.limit_options] + ["..."]
        return options

    def get_lookup_name(self):
        return f"{self.name}__latin_name"

    def get_lookup(self, path, operator, value):
        op, invert = self.get_operator(operator)
        value = self.get_lookup_value(value)

        # Build lookup for both latin_name and common_name fields
        base = "__".join(path + [self.name])
        latin_lookup = f"{base}__latin_name{op}"
        common_lookup = f"{base}__common_name{op}"

        lookup = Q(**{latin_lookup: value}) | Q(**{common_lookup: value})

        return ~lookup if invert else lookup


class FieldParent1(IntField):
    name = "parent_1_id"

    def get_lookup_name(self):
        return "parent_1__id"


class FieldParent2(IntField):
    name = "parent_2_id"

    def get_lookup_name(self):
        return "parent_2__id"


class FieldSequenceFeature(StrField):
    name = "sequence_features_name"
    suggest_options = True
    limit_options = 20

    def get_options(self, search):
        if default_option := check_search_length(search):
            return default_option

        options = list(
            SequenceFeature.objects.filter(name__icontains=search).values_list(
                "name", flat=True
            )[: self.limit_options + 1]
        )

        if len(options) > self.limit_options:
            return options[: self.limit_options] + ["..."]
        return options

    def get_lookup_name(self):
        return "gmo_register_entry__sequence_features__name"


class FieldLocation(RelationField):
    name = "location"
    related_model = LocationItem
    suggest_options = True

    def __init__(self, model):
        super().__init__(model, self.name, self.related_model)

    def get_lookup_name(self):
        return "locations"


class FieldLocationField(StrField):
    def __init__(self, field_name, lookup_name=None, suggest_options=False, model=None):
        """Search field for a specific field of the LocationItem model"""
        self.name = field_name
        self.lookup_name = lookup_name or field_name
        self.suggest_options = suggest_options
        self.model = model
        super().__init__()

    def _field_choices(self):
        """Get field choices for the specified field of the Location model, if it has any"""

        field_name = self.lookup_name.replace("location__", "")
        try:
            return Location._meta.get_field(field_name).choices
        except (FieldDoesNotExist, AttributeError):
            pass
        return []

    def get_lookup_name(self):
        return self.lookup_name

    def get_lookup(self, path, operator, value):
        """Override parent's method to replace 'location' with 'locations' in path"""

        path = [p if p != "location" else "locations" for p in path]
        return super().get_lookup(path, operator, value)

    def get_options(self, search):
        """Suggestions based on the search input, looking in the specified field of related LocationItem records"""

        options = []

        # Search through related Location model
        if self.lookup_name.startswith("location__"):
            locations = getattr(self.model, "get_model_locations", list)()
            if locations:
                field_name = self.lookup_name.replace("location__", "")
                # Apply search filtering if search term is provided
                lookup = {}
                if search:
                    lookup["%s__icontains" % self.name] = search
                # Filter locations based on the search term in the specified field
                options = (
                    locations.filter(**lookup)
                    .values_list(field_name, flat=True)
                    .order_by(field_name)
                    .distinct()
                )
                # If the field has choices defined, filter options to include only
                # those choices and replace option values with their display names
                field_choices = dict(self._field_choices())
                if field_choices:
                    options = [
                        field_choices[option]
                        for option in options
                        if option in field_choices
                    ]
        # Search through related LocationItem model
        else:
            lookup = {}
            if search:
                lookup["%s__icontains" % self.name] = search
            options = (
                self.model.objects.filter(**lookup)
                .order_by(self.lookup_name)
                .values_list(self.lookup_name, flat=True)
                .distinct()
            )

        return [str(option) for option in options]


class CollectionQLSchema(DjangoQLSchema):
    """Customize search functionality for Collection models"""

    def get_fields(self, model):
        """Define fields that can be searched"""

        # Replace 'locations' with FieldLocation -> location
        fields = [
            FieldLocation(model=self.current_model) if f == "locations" else f
            for f in self.fields
        ]

        if model == self.current_model:
            return fields
        elif model.__name__ == "User":
            return [
                SearchFieldUserUsernameWithOptions(
                    model_user_options=self.current_model
                ),
                SearchFieldUserLastnameWithOptions(
                    model_user_options=self.current_model
                ),
            ]
        elif model.__name__ == "LocationItem":
            return [
                FieldLocationField(
                    "name",
                    "location__name__name",
                    suggest_options=True,
                    model=self.current_model,
                ),
                FieldLocationField(
                    "storage_temp",
                    "location__storage_temperature",
                    suggest_options=True,
                    model=self.current_model,
                ),
                FieldLocationField(
                    "storage_format",
                    "location__storage_format",
                    suggest_options=True,
                    model=self.current_model,
                ),
                FieldLocationField(
                    "storage_level",
                    "location__level",
                    suggest_options=True,
                    model=self.current_model,
                ),
                FieldLocationField(
                    "box",
                    "box",
                    model=self.current_model,
                ),
                FieldLocationField(
                    "coordinate",
                    "coordinate",
                    model=self.current_model,
                ),
            ]

        return super().get_fields(model)
