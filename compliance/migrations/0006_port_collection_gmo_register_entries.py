from datetime import datetime, time

from django.db import connection, migrations
from django_tenants.utils import get_public_schema_name
from django.utils import timezone


FIELD_PORTING_SCHEMA = {
    "compliance_risk_group": "risk_group",
    "compliance_ecoli_strains": "ecoli_strains",
    "created_date": "organism_created_date",
    "destroyed_date": "organism_destroyed_date",
    "sequence_features": "sequence_features",
    "vector_zkbs": "zkbs_plasmid",
    "zkbs_cell_line": "zkbs_cell_line",
    "compliance_projects": "projects",
    "compliance_gentech_methods": "gentech_methods",
}

# These fields are explicit because historical migration models do not retain
# custom attributes such as _change_view_fieldsets or _compliance_enable.
DIRECT_SOURCES = {
    "CellLine": [
        "compliance_projects",
        "compliance_risk_group",
        "zkbs_cell_line",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
    "EColiStrain": [
        "compliance_projects",
        "compliance_risk_group",
        "sequence_features",
        "destroyed_date",
    ],
    "OtherBacteriumStrain": [
        "compliance_projects",
        "compliance_risk_group",
        "sequence_features",
        "destroyed_date",
    ],
    "Plasmid": [
        "compliance_projects",
        "compliance_risk_group",
        "vector_zkbs",
        "compliance_gentech_methods",
        "sequence_features",
        "compliance_ecoli_strains",
        "destroyed_date",
    ],
    "SaCerevisiaeStrain": [
        "compliance_projects",
        "compliance_risk_group",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
    "ScPombeStrain": [
        "compliance_projects",
        "compliance_risk_group",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
    "VirusInsect": [
        "compliance_projects",
        "compliance_risk_group",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
    "VirusMammalian": [
        "compliance_projects",
        "compliance_risk_group",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
    "WormStrain": [
        "compliance_projects",
        "compliance_risk_group",
        "compliance_gentech_methods",
        "sequence_features",
        "destroyed_date",
    ],
}

DIRECT_CATEGORIES = {
    "CellLine": "established_human",
    "EColiStrain": "microorganism",
    "OtherBacteriumStrain": "microorganism",
    "Plasmid": "microorganism",
    "SaCerevisiaeStrain": "microorganism",
    "ScPombeStrain": "microorganism",
    "VirusInsect": "established_human",
    "VirusMammalian": "established_human",
    "WormStrain": "animal_plant",
}

# Through-model entries inherit the parent GMO fields, then override them with
# relationship-specific fields. The history array stores a related-object ID
# except for transient viruses, whose array intentionally stores the through ID.
THROUGH_SOURCES = {
    "CellLineEpisomalPlasmid": {
        "parent_model": "CellLine",
        "parent_field": "cell_line",
        "history_model": "HistoricalCellLine",
        "history_field": "history_episomal_plasmids",
        "history_id_field": "plasmid_id",
        "fields": [
            "compliance_projects",
            "created_date",
            "destroyed_date",
        ],
    },
    "CellLineVirusTransient": {
        "parent_model": "CellLine",
        "parent_field": "cell_line",
        "history_model": "HistoricalCellLine",
        "history_field": "history_viruses_transient",
        "history_id_field": "id",
        "fields": [
            "compliance_projects",
            "created_date",
            "destroyed_date",
        ],
    },
    "SaCerevisiaeStrainEpisomalPlasmid": {
        "parent_model": "SaCerevisiaeStrain",
        "parent_field": "sacerevisiae_strain",
        "history_model": "HistoricalSaCerevisiaeStrain",
        "history_field": "history_episomal_plasmids",
        "history_id_field": "plasmid_id",
        "fields": [
            "compliance_projects",
            "created_date",
            "destroyed_date",
        ],
    },
    "ScPombeStrainEpisomalPlasmid": {
        "parent_model": "ScPombeStrain",
        "parent_field": "scpombe_strain",
        "history_model": "HistoricalScPombeStrain",
        "history_field": "history_episomal_plasmids",
        "history_id_field": "plasmid_id",
        "fields": [
            "compliance_projects",
            "created_date",
            "destroyed_date",
        ],
    },
}

# Add the operation represented by each source entry when it is not already
# present in the imported gentech_methods relation.
MODEL_GENTECH_METHODS = {
    "CellLineEpisomalPlasmid": "transfection",
    "SaCerevisiaeStrainEpisomalPlasmid": "transformation",
    "ScPombeStrainEpisomalPlasmid": "transformation",
    "CellLineVirusTransient": "transduction",
    "Plasmid": "transformation",
}


def _date_at_morning(value):
    if value is None or isinstance(value, datetime):
        return value
    return timezone.make_aware(
        datetime.combine(value, time(9, 0)),
        timezone.get_default_timezone(),
    )


def _split_source_fields(source, field_names, destination_model):
    ordinary = {}
    many_to_many = {}

    for source_name in field_names:
        destination_name = FIELD_PORTING_SCHEMA[source_name]
        destination_field = destination_model._meta.get_field(destination_name)

        if destination_field.many_to_many:
            # Store IDs rather than model instances so historical state models from
            # different apps can be combined without requiring live model classes.
            many_to_many[destination_name] = list(
                getattr(source, source_name).values_list("pk", flat=True)
            )
        elif destination_field.many_to_one:
            ordinary[destination_field.attname] = getattr(source, f"{source_name}_id")
        else:
            ordinary[destination_name] = getattr(source, source_name)

    return ordinary, many_to_many


def _history_additions(history_model, parent_id, history_field):
    """Return array-field additions by comparing consecutive historical states."""
    history = history_model.objects.filter(id=parent_id).order_by(
        "-history_date", "-history_id"
    )
    snapshots = list(history.values(history_field, "last_changed_date_time"))
    additions = []

    for newer, older in zip(snapshots, snapshots[1:]):
        new_ids = set(newer[history_field] or [])
        old_ids = set(older[history_field] or [])
        for related_id in sorted(new_ids - old_ids):
            additions.append(
                {
                    "id": related_id,
                    "date_time": newer["last_changed_date_time"],
                }
            )

    return additions


def _build_entry(
    apps,
    source,
    source_model_name,
    destination_model,
    fields,
    parent_config,
    history_cache,
):
    ordinary, many_to_many = _split_source_fields(source, fields, destination_model)
    created_by_id = getattr(source, "created_by_id", None)
    created_date_time = getattr(source, "created_date_time", None)

    if parent_config is not None:
        parent = getattr(source, parent_config["parent_field"])
        parent_fields = DIRECT_SOURCES[parent_config["parent_model"]]
        parent_ordinary, parent_many_to_many = _split_source_fields(
            parent, parent_fields, destination_model
        )
        ordinary = {**parent_ordinary, **ordinary}
        many_to_many = {**parent_many_to_many, **many_to_many}
        created_by_id = created_by_id or getattr(parent, "created_by_id", None)

        project_ids = many_to_many.get("projects", [])
        if project_ids:
            Project = apps.get_model("compliance", "Project")
            project_levels = list(
                Project.objects.filter(pk__in=project_ids)
                .exclude(safety_level__isnull=True)
                .values_list("safety_level", flat=True)
            )
        else:
            project_levels = []

        if getattr(source, "s2_work_episomal_plasmid", False):
            project_levels.append(2)

        if project_levels:
            ordinary["risk_group"] = max(
                ordinary.get("risk_group") or 0,
                max(project_levels),
            )

        history_key = (
            parent_config["history_model"],
            parent.pk,
            parent_config["history_field"],
        )
        if history_key not in history_cache:
            HistoricalParent = apps.get_model(
                "collection", parent_config["history_model"]
            )
            history_cache[history_key] = _history_additions(
                HistoricalParent,
                parent.pk,
                parent_config["history_field"],
            )

        history_id = getattr(source, parent_config["history_id_field"])
        matching_changes = [
            change
            for change in history_cache[history_key]
            if change["id"] == history_id and change["date_time"] is not None
        ]
        if matching_changes:
            created_date_time = matching_changes[0]["date_time"]
        else:
            created_date_time = _date_at_morning(
                getattr(source, "created_date", None)
            ) or getattr(parent, "created_date_time", None)

    english_name = MODEL_GENTECH_METHODS.get(source_model_name)
    if english_name is not None:
        # Use get() deliberately: a missing or ambiguous catalog entry must stop
        # the migration rather than silently choosing the wrong method.
        GenTechMethod = apps.get_model("compliance", "GenTechMethod")
        method_id = GenTechMethod.objects.get(english_name__iexact=english_name).pk
        methods = many_to_many.setdefault("gentech_methods", [])
        if method_id not in methods:
            methods.append(method_id)

    return {
        "source_model": source_model_name,
        "source_id": source.pk,
        "ordinary": ordinary,
        "many_to_many": many_to_many,
        "created_by_id": created_by_id,
        "created_date_time": created_date_time,
        "agent_category": DIRECT_CATEGORIES[
            parent_config["parent_model"]
            if parent_config is not None
            else source_model_name
        ],
    }


def _create_destination_entry(apps, destination_model, content_type_id, entry):
    History = apps.get_model("compliance", "HistoricalGmoRegisterEntry")

    history_arrays = {}
    for target_name, related_ids in entry["many_to_many"].items():
        history_arrays[f"history_{target_name}"] = sorted(related_ids)

    destination = destination_model.objects.create(
        content_type_id=content_type_id,
        object_id=entry["source_id"],
        **entry["ordinary"],
        **history_arrays,
    )
    for target_name, related_ids in entry["many_to_many"].items():
        getattr(destination, target_name).set(related_ids)

    imported_date_time = entry["created_date_time"]
    if imported_date_time is None:
        raise ValueError(
            "No creation timestamp could be recovered for "
            f"{entry['source_model']}:{entry['source_id']}"
        )

    # Bypass auto_now/auto_now_add after the initial save so the imported
    # timestamps are preserved on the live record.
    destination_model.objects.filter(pk=destination.pk).update(
        created_date_time=imported_date_time,
        last_changed_date_time=imported_date_time,
    )

    # Historical migration models do not have SimpleHistory's live manager, so
    # create the creation snapshot explicitly.
    History.objects.create(
        id=destination.pk,
        object_id=destination.object_id,
        content_type_id=destination.content_type_id,
        risk_group=destination.risk_group,
        zkbs_plasmid_id=destination.zkbs_plasmid_id,
        zkbs_cell_line_id=destination.zkbs_cell_line_id,
        organism_created_date=destination.organism_created_date,
        organism_destroyed_date=destination.organism_destroyed_date,
        created_date_time=imported_date_time,
        last_changed_date_time=imported_date_time,
        history_date=imported_date_time,
        history_type="+",
        history_change_reason="Ported legacy GMO register data",
        history_user_id=entry["created_by_id"],
        **history_arrays,
    )


def _create_dummy_biological_agent_entry(apps, content_type_id, entry):
    """Create a neutral placeholder to be populated with biological logic later."""
    Destination = apps.get_model("compliance", "BiologicalAgentRegisterEntry")
    History = apps.get_model("compliance", "HistoricalBiologicalAgentRegisterEntry")
    imported_date_time = entry["created_date_time"]

    # These values are deliberately database-safe placeholders, not inferred
    # biological facts. This helper is the future extension point for that logic.
    destination = Destination.objects.create(
        content_type_id=content_type_id,
        object_id=entry["source_id"],
        agent_category=entry["agent_category"],
        sensitizing=False,
        toxic=False,
        infectious=("-" if entry["agent_category"] == "established_human" else ""),
        risk_group=str(entry["ordinary"].get("risk_group") or ""),
    )
    Destination.objects.filter(pk=destination.pk).update(
        created_date_time=imported_date_time,
        last_changed_date_time=imported_date_time,
    )

    History.objects.create(
        id=destination.pk,
        object_id=destination.object_id,
        content_type_id=destination.content_type_id,
        agent_category=destination.agent_category,
        sensitizing=destination.sensitizing,
        toxic=destination.toxic,
        infectious=destination.infectious,
        risk_group=destination.risk_group,
        created_date_time=imported_date_time,
        last_changed_date_time=imported_date_time,
        history_date=imported_date_time,
        history_type="+",
        history_change_reason=("Ported alongside GMO register data (placeholder)"),
        history_user_id=entry["created_by_id"],
    )


def port_gmo_register_entries(apps, schema_editor):
    # django-tenants invokes tenant-app migrations once per selected tenant schema.
    # Do not switch schemas here: the connection is already pointed at the tenant
    # and using schema_context during a migration can corrupt the migration state.
    if connection.schema_name == get_public_schema_name():
        return

    ContentType = apps.get_model("contenttypes", "ContentType")
    Destination = apps.get_model("compliance", "GmoRegisterEntry")
    History = apps.get_model("compliance", "HistoricalGmoRegisterEntry")
    BiologicalDestination = apps.get_model("compliance", "BiologicalAgentRegisterEntry")
    BiologicalHistory = apps.get_model(
        "compliance", "HistoricalBiologicalAgentRegisterEntry"
    )
    history_cache = {}

    Destination.objects.all().delete()
    History.objects.all().delete()
    BiologicalDestination.objects.all().delete()
    BiologicalHistory.objects.all().delete()

    for model_name, fields in DIRECT_SOURCES.items():
        Source = apps.get_model("collection", model_name)
        content_type = ContentType.objects.get(
            app_label="collection", model=model_name.lower()
        )
        for source in Source.objects.order_by("pk").iterator():
            entry = _build_entry(
                apps,
                source,
                model_name,
                Destination,
                fields,
                None,
                history_cache,
            )
            _create_destination_entry(apps, Destination, content_type.pk, entry)
            _create_dummy_biological_agent_entry(apps, content_type.pk, entry)

    for model_name, config in THROUGH_SOURCES.items():
        Source = apps.get_model("collection", model_name)
        content_type = ContentType.objects.get(
            app_label="collection", model=model_name.lower()
        )
        for source in Source.objects.order_by("pk").iterator():
            entry = _build_entry(
                apps,
                source,
                model_name,
                Destination,
                config["fields"],
                config,
                history_cache,
            )
            _create_destination_entry(apps, Destination, content_type.pk, entry)
            _create_dummy_biological_agent_entry(apps, content_type.pk, entry)


class Migration(migrations.Migration):
    dependencies = [
        (
            "compliance",
            "0005_historicalgmoregisterentry_gmoregisterentry_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(
            port_gmo_register_entries,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
