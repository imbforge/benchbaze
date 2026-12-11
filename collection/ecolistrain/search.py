from collection.shared.search import (
    FieldCreated,
    FieldLastChanged,
    FieldUse,
)
from collection.shared.search import CollectionQLSchema


class EColiStrainQLSchema(CollectionQLSchema):
    """DjangoQL schema for EColiStrain collection model"""

    fields = [
        "id",
        "name",
        "resistance",
        "genotype",
        "supplier",
        FieldUse(),
        "purpose",
        "note",
        "created_by",
        FieldCreated(),
        FieldLastChanged(),
        "locations",
    ]
