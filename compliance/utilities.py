from django.contrib.contenttypes.models import ContentType
from django.db.models import (
    Case,
    CharField,
    F,
    OuterRef,
    Subquery,
    Value,
    When,
)


def get_species_expression(model):
    """Build a species expression for a content model or its parent collection."""

    source_model = model
    source_prefix = ""

    # For models with a parent_collection_object attribute, we get the species from the parent model.
    # These are typical episomal plasmid or transient transduction events that are linked
    # to a cell line or strain
    parent_field_name = (
        "helper_cellline"
        if hasattr(model, "helper_cellline")
        else getattr(model, "_inline_foreignkey_fieldname", None)
        if hasattr(model, "parent_collection_object")
        else None
    )

    if parent_field_name:
        parent_field = model._meta.get_field(parent_field_name)
        source_model = parent_field.remote_field.model
        source_prefix = f"{parent_field_name}__"

    # For other models, check if they have a _storage_requires_species attribute
    # _storage_requires_species can be either a boolean or a string.
    # If it's a string, thi sring is the species name
    # If it's a boolean, it indicates that the species should be retrieved from
    # the species/organism field of the model.
    required_species = getattr(source_model, "_storage_requires_species", False)
    if isinstance(required_species, str):
        return Value(required_species, output_field=CharField())

    # Check if the model has a species or organism field
    species_field = next(
        (
            field
            for field in source_model._meta.fields
            if field.name in ("species", "organism")
        ),
        None,
    )

    # If the model has a species or organism field, build a subquery to retrieve the species value
    if species_field is not None:
        # Build the lookup for the species field, considering if it's a relation or not
        species_lookup = f"{source_prefix}{species_field.name}"
        if species_field.is_relation:
            species_lookup = f"{species_lookup}__latin_name"

        # Build the source queryset to retrieve the species value from the related model
        source_queryset = model.objects.filter(pk=OuterRef("object_id"))

        # If is a CharField with choices, we need to map the stored value to the display
        # label using a Case expression
        if species_field.choices:
            # Build a Case expression to map the stored value to the display label
            species_expression = Case(
                *(
                    When(
                        **{species_lookup: value},
                        then=Value(str(label)),
                    )
                    for value, label in species_field.flatchoices
                ),
                default=F(species_lookup),
                output_field=CharField(),
            )
            source_queryset = source_queryset.values(parent_species=species_expression)
        else:
            source_queryset = source_queryset.values(species_lookup)

        return Subquery(
            source_queryset[:1],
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
