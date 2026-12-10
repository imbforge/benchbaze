from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q, Subquery
from django.utils.text import capfirst
from djangoql.schema import IntField, StrField

RELATIONSHIPS = {
    "celllineepisomalplasmid": {
        "model": "collection.CellLineEpisomalPlasmid",
        "parent": "cell_line_id",
        "child": "plasmid_id",
    },
    "celllinevirusmammaliantransient": {
        "model": "collection.CellLineVirusTransient",
        "parent": "cell_line_id",
        "child": "virus_mammalian_id",
    },
    "celllinevirusinsecttransient": {
        "model": "collection.CellLineVirusTransient",
        "parent": "cell_line_id",
        "child": "virus_insect_id",
    },
    "sacerevisiaestrainepisomalplasmid": {
        "model": "collection.SaCerevisiaeStrainEpisomalPlasmid",
        "parent": "sacerevisiae_strain_id",
        "child": "plasmid_id",
    },
    "scpombestrainepisomalplasmid": {
        "model": "collection.ScPombeStrainEpisomalPlasmid",
        "parent": "scpombe_strain_id",
        "child": "plasmid_id",
    },
}


class RelationshipIdField(IntField):
    def __init__(self, role, **kwargs):
        self.role = role
        super().__init__(**kwargs)

    def get_lookup(self, path, operator, value):
        """Get a lookup for the given role (parent or child fields on a "through" model) and value.

        This method constructs a Q object that can be used to filter register entries based on
        their relationships to other models."""

        if operator != "=":
            raise ValueError(f"{self.name} currently only supports =")

        # Build a lookup for the given role (parent or child) and value
        # When parent is specified, we include entries where the content_object is also the parent
        lookup = Q(object_id=value) if self.role == "parent" else Q(pk__in=[])

        # Add lookups for each relationship type
        for config in RELATIONSHIPS.values():
            relationship_model = apps.get_model(config["model"])
            content_type = ContentType.objects.get_for_model(relationship_model)

            relationship_ids = relationship_model.objects.filter(
                **{config[self.role]: value}
            ).values("pk")

            lookup |= Q(
                content_type_id=content_type.pk,
                object_id__in=Subquery(relationship_ids),
            )

        return lookup


class ComplianceRegisterEntryParentIdField(RelationshipIdField):
    name = "parent_id"

    def __init__(self, **kwargs):
        super().__init__(role="parent", **kwargs)


class ComplianceRegisterEntryChildIdField(RelationshipIdField):
    name = "child_id"

    def __init__(self, **kwargs):
        super().__init__(role="child", **kwargs)


class ComplianceRegisterRecordTypeModelField(StrField):
    name = "record_type"
    suggest_options = True

    def get_content_types(self):
        """Get all content types that have a corresponding register entry"""

        content_type_ids = self.model.objects.values_list(
            "content_type_id", flat=True
        ).distinct()
        return ContentType.objects.filter(pk__in=content_type_ids).select_related()

    def get_options(self, search):
        """Get a list of model names that can be searched, filtered by the search term if provided."""

        options = []

        # Get all content types that have a corresponding register entry
        for content_type in self.get_content_types():
            model = content_type.model_class()
            if model is None:
                continue

            verbose_name = str(model._meta.verbose_name)

            if search.casefold() in verbose_name.casefold():
                options.append(capfirst(verbose_name))

        return sorted(set(options))

    def get_lookup(self, path, operator, value):
        """Get a lookup for the searched content type/model."""

        if operator not in ("=", "!="):
            raise ValueError("model currently only supports = and !=")

        content_type_ids = []

        # Get all content types that have a corresponding register entry
        for content_type in self.get_content_types():
            model = content_type.model_class()
            if model is None:
                continue

            # Check if the verbose name of the model matches the provided value (case-insensitive)
            if str(model._meta.verbose_name).casefold() == str(value).casefold():
                content_type_ids.append(content_type.pk)

        lookup = Q(content_type_id__in=content_type_ids)
        return ~lookup if operator == "!=" else lookup


class ComplianceRegisterEntryParentSpeciesField(StrField):
    name = "parent_species"
