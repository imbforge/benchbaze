from collection.shared.admin import (
    FieldCreated,
    FieldLastChanged,
    FieldSpecies,
    FieldUse,
)
from collection.shared.search import CollectionQLSchema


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
