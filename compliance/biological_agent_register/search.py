from djangoql.schema import DjangoQLSchema

from compliance.search import (
    ComplianceRegisterEntryChildIdField,
    ComplianceRegisterEntryParentIdField,
    ComplianceRegisterEntryParentSpeciesField,
    ComplianceRegisterRecordTypeModelField,
)

from .models import BiologicalAgentRegisterEntry


class BiologicalAgentRegisterEntryQLSchema(DjangoQLSchema):
    include = (BiologicalAgentRegisterEntry,)

    def get_fields(self, model):
        """Define fields that can be searched"""
        return [
            ComplianceRegisterRecordTypeModelField(model=model),
            ComplianceRegisterEntryParentIdField(),
            ComplianceRegisterEntryParentSpeciesField(),
            ComplianceRegisterEntryChildIdField(),
            "infectious",
            "agent_category",
            "sensitizing",
            "toxic",
            "risk_group",
            "created_date_time",
            "last_changed_date_time",
        ]
