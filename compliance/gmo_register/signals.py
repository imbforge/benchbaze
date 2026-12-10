from django.db import transaction
from django.db.models.signals import m2m_changed, pre_save
from simple_history.signals import post_create_historical_record

from common.admin import save_history_field

from .models import GmoRegisterEntry

HistoricalGmoRegisterEntry = GmoRegisterEntry.history.model


def _reset_created_history(sender, instance, **kwargs):
    """Reset the last created history ID before saving the instance."""
    if isinstance(instance, GmoRegisterEntry):
        instance._last_created_history_id = None


def _record_created_history(sender, instance, history_instance, **kwargs):
    """Attach the last created history ID to a GmoRegisterEntry instance after
    creating a historical record."""
    if isinstance(instance, GmoRegisterEntry) and history_instance is not None:
        instance._last_created_history_id = history_instance.pk


def _clear_created_history_after_commit(instance):
    """Clear the last created history ID after the transaction is committed."""
    if getattr(instance, "_last_created_history_id", None) is not None:
        instance._last_created_history_id = None


def _make_m2m_history_handler(history_field_name):
    def _handler(sender, instance, action, reverse, **kwargs):
        if reverse or action not in {"post_add", "post_remove", "post_clear"}:
            return
        if not isinstance(instance, GmoRegisterEntry) or not instance.pk:
            return

        history_id = getattr(instance, "_last_created_history_id", None)
        latest_history = (
            instance.history.filter(pk=history_id).first()
            if history_id is not None
            else instance.history.order_by("-history_date", "-history_id").first()
        )

        save_history_field(instance, latest_history, history_field_name)

        if history_id is not None:
            transaction.on_commit(lambda: _clear_created_history_after_commit(instance))

    return _handler


# Before saving a GmoRegisterEntry instance, remove any stale _last_created_history_id
pre_save.connect(
    _reset_created_history,
    sender=GmoRegisterEntry,
    dispatch_uid="gmo_register_entry_reset_created_history",
)

# After creating a historical record for a GmoRegisterEntry instance, attach _last_created_history_id
post_create_historical_record.connect(
    _record_created_history,
    sender=HistoricalGmoRegisterEntry,
    dispatch_uid="gmo_register_entry_record_created_history",
)

# Sync the history of GmoRegisterEntry when a ManyToMany field is changed
for history_field_name in GmoRegisterEntry._history_array_fields:
    field_name = history_field_name.removeprefix("history_")
    m2m_changed.connect(
        _make_m2m_history_handler(history_field_name),
        sender=getattr(GmoRegisterEntry, field_name).through,
        dispatch_uid=f"gmo_register_entry_sync_{field_name}",
    )
