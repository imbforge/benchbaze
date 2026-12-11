from collection.shared.admin import (
    FieldCreated,
    FieldLastChanged,
    FieldSequenceFeature,
    FieldUse,
)
from collection.shared.search import CollectionQLSchema


class PlasmidQLSchema(CollectionQLSchema):
    """DjangoQL schema for Plasmid collection model"""

    def __init__(self, model):
        self.fields = [
            "id",
            "name",
            "other_name",
            "parent_vector",
            "selection",
            FieldUse(),
            "construction_feature",
            "received_from",
            "note",
            "reference",
            "storage_type",
            "created_by",
            FieldCreated(),
            FieldLastChanged(),
            FieldSequenceFeature(model=model),
            "locations",
        ]
        super().__init__(model)
