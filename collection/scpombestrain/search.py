from collection.shared.search import (
    CollectionQLSchema,
    FieldCassettePlasmidM2M,
    FieldCreated,
    FieldEpisomalPlasmidM2M,
    FieldIntegratedPlasmidM2M,
    FieldLastChanged,
    FieldParent1,
    FieldParent2,
)


class ScPombeStrainQLSchema(CollectionQLSchema):
    """GraphQL schema for ScPombeStrain collection model"""

    fields = [
        "id",
        "box_number",
        FieldParent1(),
        FieldParent2(),
        "parental_strain",
        "mating_type",
        "auxotrophic_marker",
        "name",
        FieldIntegratedPlasmidM2M(),
        FieldCassettePlasmidM2M(),
        FieldEpisomalPlasmidM2M(),
        "phenotype",
        "received_from",
        "comment",
        "created_by",
        FieldCreated(),
        FieldLastChanged(),
        "locations",
    ]
