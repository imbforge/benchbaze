from django.db.models import Prefetch


def group_projects_by_parent(projects):
    """Group projects by their parent project, returning a list of parent projects
    with their child projects attached"""

    parent_projects = {}
    for project in projects:
        parent = project.parent_project if project.parent_project_id else project
        if parent.pk not in parent_projects:
            parent.child_projects = []
            parent_projects[parent.pk] = parent
        if project.parent_project_id:
            parent_projects[parent.pk].child_projects.append(project)
    return list(parent_projects.values())


def build_formz_context(gmo_register_entry, compliance_header):
    """Build context for Formblatt Z template"""

    content_object = gmo_register_entry.content_object

    # We "prefetch" related objects to avoid multiple queries in the template
    sequence_features = list(content_object.gmo_register_sequence_features)
    projects = group_projects_by_parent(
        gmo_register_entry.projects.select_related("parent_project")
    )
    ecoli_strains = list(gmo_register_entry.ecoli_strains.all())
    gentech_methods = list(gmo_register_entry.gentech_methods.all())
    locations = list(content_object.gmo_register_locations)

    # Prefetch related instock plasmids and their associated GMO register entries
    gmo_register_entry_model = type(gmo_register_entry)
    instock_plasmids = list(
        content_object.all_instock_plasmids.prefetch_related(
            Prefetch(
                "gmo_register_entry",
                queryset=gmo_register_entry_model.objects.select_related(
                    "zkbs_plasmid"
                ),
                to_attr="prefetched_gmo_register_entry_list",
            )
        )
    )

    # Update each instock plasmid with its associated zkbs_plasmid from the GMO register entry
    for plasmid in instock_plasmids:
        entry = (
            plasmid.prefetched_gmo_register_entry_list[0]
            if plasmid.prefetched_gmo_register_entry_list
            else None
        )
        plasmid.gmo_register_zkbs_plasmid = entry.zkbs_plasmid if entry else None

    # Prefetch related instock viruses
    instock_viruses = list(getattr(content_object, "all_instock_viruses", []))
    integrated_dna_oligos = getattr(content_object, "integrated_dna_oligos", None)
    integrated_dna_oligos = (
        integrated_dna_oligos.all()
        if hasattr(integrated_dna_oligos, "all")
        else integrated_dna_oligos
    )

    return {
        "compliance_header": compliance_header,
        "gmo_register_entry": gmo_register_entry,
        "content_object": content_object,
        "effective_zkbs_cell_line": (gmo_register_entry.get_effective_zkbs_cell_line()),
        "projects": projects,
        "ecoli_strains": ecoli_strains,
        "gentech_methods": gentech_methods,
        "locations": locations,
        "instock_plasmids": instock_plasmids,
        "instock_viruses": instock_viruses,
        "integrated_dna_oligos": list(integrated_dna_oligos or []),
        "sequence_features_uncommon": [
            feature for feature in sequence_features if not feature.common_feature
        ],
        "sequence_features_common": [
            feature for feature in sequence_features if feature.common_feature
        ],
    }
