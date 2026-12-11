from collection.shared.search import (
    CollectionQLSchema,
    FieldCreated,
    FieldLastChanged,
    FieldSpecies,
    FieldUse,
)


class OtherBacteriumStrainQLSchema(CollectionQLSchema):
    """DjangoQL schema for OtherBacteriumStrain collection model"""

    fields = [
        "id",
        "name",
        FieldSpecies("species", "show_for_other_bacterium_strain"),
        "genotype",
        "background",
        "resistance",
        "supplier",
        FieldUse(),
        "note",
        "created_by",
        FieldCreated(),
        FieldLastChanged(),
        "locations",
    ]
