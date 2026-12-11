from collection.shared.admin import (
    FieldCassettePlasmidM2M,
    FieldCreated,
    FieldEpisomalPlasmidM2M,
    FieldIntegratedPlasmidM2M,
    FieldLastChanged,
    FieldParent1,
    FieldParent2,
    FieldUse,
)
from collection.shared.search import CollectionQLSchema


class SaCerevisiaeStrainQLSchema(CollectionQLSchema):
    """GraphQL schema for SaCerevisiaeStrain collection model"""

    fields = [
        "id",
        "name",
        "relevant_genotype",
        "mating_type",
        "chromosomal_genotype",
        FieldParent1(),
        FieldParent2(),
        "parental_strain",
        "construction",
        "modification",
        FieldIntegratedPlasmidM2M(),
        FieldCassettePlasmidM2M(),
        FieldEpisomalPlasmidM2M(),
        "plasmids",
        "selection",
        "phenotype",
        "background",
        "received_from",
        FieldUse(),
        "note",
        "reference",
        "created_by",
        FieldCreated(),
        FieldLastChanged(),
        "locations",
    ]
