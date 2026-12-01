from django.contrib.contenttypes.models import ContentType
from django.db.models import (
    Case,
    CharField,
    OuterRef,
    Subquery,
    Value,
    When,
)


def get_species_expression(model):
    """Build a species expression for a content model or its parent collection."""

    source_model = model
    source_prefix = ""

    # Resolve species from a parent/helper collection when applicable.
    parent_field_name = (
        "helper_cellline"
        if hasattr(model, "helper_cellline")
        else getattr(model, "_inline_foreignkey_fieldname", None)
        if hasattr(model, "_parent_obj")
        else None
    )

    if parent_field_name:
        parent_field = model._meta.get_field(parent_field_name)
        source_model = parent_field.remote_field.model
        source_prefix = f"{parent_field_name}__"

    # For other models, check if they have a _storage_requires_species attribute which
    # contains either a boolean or a string.
    # If it's a string, it is the species name
    # If it's a boolean, it indicates that the species should be retrieved from the species/organism field of the model.
    required_species = getattr(source_model, "_storage_requires_species", False)
    if isinstance(required_species, str):
        return Value(required_species, output_field=CharField())

    # Check if the model has a species or organism field
    species_field_name = next(
        (
            field.name
            for field in source_model._meta.fields
            if field.name in ("species", "organism")
        ),
        None,
    )

    # If the model has a species or organism field, return a Subquery to get the latin_name of the species
    if species_field_name is not None:
        return Subquery(
            model.objects.filter(pk=OuterRef("object_id")).values(
                f"{source_prefix}{species_field_name}__latin_name"
            )[:1],
            output_field=CharField(),
        )

    return None


def annotate_queryset_with_parent_species(queryset):
    """Annotate a queryset with species information."""

    species_conditions = []

    # Build a list of When conditions for each content type in the queryset
    content_type_ids = queryset.values_list("content_type", flat=True).distinct()
    for content_type in ContentType.objects.filter(pk__in=content_type_ids):
        # Get the model class for the content type
        model = content_type.model_class()
        if model is None:
            continue

        # Get the species expression for the model
        species_expression = get_species_expression(model)
        if species_expression is None:
            continue

        # Add a When condition for this content type and its species expression
        species_conditions.append(
            When(
                content_type_id=content_type.pk,
                then=species_expression,
            )
        )

    return queryset.annotate(
        parent_species=Case(
            *species_conditions,
            default=Value(None),
            output_field=CharField(),
        )
    )
