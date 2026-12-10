from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models.functions import Lower

from compliance.gmo_register.models import GmoRegisterEntry, SequenceFeature


def get_gmo_register_entry(obj):
    """Return the GMO register entry associated with a collection object."""

    if obj is None:
        return None

    relation = getattr(obj, "gmo_register_entry", None)
    if relation is None:
        return None

    return next(iter(relation.all()), None)


def get_gmo_register_sequence_features(gmo_register_objects):
    """Collect sequence features from all supplied GMO register objects."""

    # Build a mapping of content type IDs to sets of object IDs for the given GMO register content_objects
    object_ids_by_content_type = {}
    direct_objects_by_content_type = {}
    for obj in gmo_register_objects:
        if obj.pk is None:
            continue

        content_type = ContentType.objects.get_for_model(obj)
        object_ids_by_content_type.setdefault(content_type.pk, set()).add(obj.pk)

        # If the object has a sequence features field itself, add it to the direct_objects_by_content_type mapping
        if hasattr(obj, "sequence_features"):
            direct_objects_by_content_type.setdefault(content_type, set()).add(obj.pk)

    # If there are no objects to query, return an empty queryset
    if not object_ids_by_content_type:
        return SequenceFeature.objects.none()

    # Create a filter for GmoRegisterEntry objects based on the content type and object IDs
    entries_filter = models.Q()
    for content_type_id, object_ids in object_ids_by_content_type.items():
        entries_filter |= models.Q(
            content_type_id=content_type_id,
            object_id__in=object_ids,
        )

    # Get the sequence feature IDs from the GmoRegisterEntry objects that match the filter
    feature_ids = set(
        GmoRegisterEntry.objects.filter(entries_filter).values_list(
            "sequence_features__pk",
            flat=True,
        )
    )

    # Get the sequence feature IDs from the direct objects that have a sequence features field
    # For now this is for Oligo
    for content_type, object_ids in direct_objects_by_content_type.items():
        direct_feature_ids = (
            content_type.model_class()
            .objects.filter(pk__in=object_ids)
            .values_list("sequence_features__pk", flat=True)
        )
        feature_ids.update(
            feature_id for feature_id in direct_feature_ids if feature_id is not None
        )

    return SequenceFeature.objects.filter(pk__in=feature_ids).order_by(
        Lower("name"), "name"
    )
