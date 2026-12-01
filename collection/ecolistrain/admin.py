from collection.shared.admin import (
    AddLocationInline,
    BiologicalAgentRegistryEntryFormSetInline,
    CollectionUserProtectionAdmin,
    CustomGuardedModelAdmin,
    LocationInline,
)
from common.admin import (
    AddDocFileInlineMixin,
    DocFileInlineMixin,
)

from .models import EColiStrainDoc
from .search import EColiStrainQLSchema


class EcoliStrainDocInline(DocFileInlineMixin):
    """Inline to view existing E. coli strain documents"""

    model = EColiStrainDoc


class EColiStrainAddDocInline(AddDocFileInlineMixin):
    """Inline to add new E. coli strain documents"""

    model = EColiStrainDoc


class EColiStrainAdmin(CustomGuardedModelAdmin, CollectionUserProtectionAdmin):
    djangoql_schema = EColiStrainQLSchema
    inlines = [
        BiologicalAgentRegistryEntryFormSetInline,
        LocationInline,
        AddLocationInline,
        EcoliStrainDocInline,
        EColiStrainAddDocInline,
    ]
