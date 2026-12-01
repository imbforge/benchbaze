from django import forms
from django.contrib.admin.widgets import AdminFileWidget
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet
from django.contrib.contenttypes.models import ContentType
from django.forms import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils.html import format_html

from compliance.models import BiologicalAgentRegisterEntry


class PersistentClearableFileInput(AdminFileWidget):
    """A ClearableFileInput that adds a hidden <name>_temp_path input when
    temp_path has been set on the widget instance

    The view is responsible for:
    - Saving the uploaded file to a temporary location on the first (failing)
      POST and storing the relative path + original filename on the request
    - Creating this widget via get_form with those values
    - Restoring the file from the temp path on the next POST (when no file
      is re-uploaded by the browser)
    """

    def __init__(self, *args, temp_path=None, original_filename=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.temp_path = temp_path
        self.original_filename = original_filename

    def render(self, name, value, attrs=None, renderer=None):
        html = super().render(name, value, attrs, renderer)
        if self.temp_path:
            html = html + format_html(
                '<input type="hidden" name="{}_temp_path" value="{}">',
                name,
                self.temp_path,
            )
        return html


class LocationCheckNumberInlineFormSet(BaseGenericInlineFormSet):
    def clean(self):
        """Check how many locations have been assigned to instance.
        If location is mandatory and no location has been assigned,
        raise ValidationError."""
        super().clean()

        errors = []

        # Get all forms that are not marked for deletion and have a
        # location assigned (that is they are not empty)
        forms = [
            form.cleaned_data
            for form in self.forms
            if form.cleaned_data.get("location", None)
            and not form.cleaned_data.get("DELETE", False)
        ]

        # Storage for the parent model
        storage = getattr(self.instance, "get_model_storage", lambda: None)()

        # If location is mandatory, check that at least one location is provided
        if storage and storage.mandatory_location and len(forms) == 0:
            # New object or existing object with no existing locations
            if not self.instance.pk or (
                self.instance.pk and not self.instance.locations.exists()
            ):
                raise ValidationError(
                    f"At least one {self.model._meta.verbose_name if self.model else 'item'} is required."
                )

        if errors:
            raise ValidationError(errors)


class InlineFormForBiologicalAgentRegistryFields(forms.ModelForm):
    registry_fields = (
        "infectious",
        "agent_category",
        "sensitizing",
        "toxic",
        "risk_group",
    )

    biological_agent_infectious = BiologicalAgentRegisterEntry._meta.get_field(
        "infectious"
    ).formfield()
    biological_agent_agent_category = BiologicalAgentRegisterEntry._meta.get_field(
        "agent_category"
    ).formfield()
    biological_agent_sensitizing = BiologicalAgentRegisterEntry._meta.get_field(
        "sensitizing"
    ).formfield()
    biological_agent_toxic = BiologicalAgentRegisterEntry._meta.get_field(
        "toxic"
    ).formfield()
    biological_agent_risk_group = BiologicalAgentRegisterEntry._meta.get_field(
        "risk_group"
    ).formfield()

    def __init__(self, *args, registry_fields=None, **kwargs):
        super().__init__(*args, **kwargs)

        # Only keep the registry fields the inline displays; hidden required
        # fields would otherwise fail validation without any visible error
        if registry_fields is not None:
            self.registry_fields = tuple(registry_fields)
            for field_name in type(self).registry_fields:
                if field_name not in self.registry_fields:
                    self.fields.pop(f"biological_agent_{field_name}", None)

        if not self.instance.pk:
            return

        # Pre-populate the biological agent register entry fields if a registry entry exists for this instance
        registry_entry = BiologicalAgentRegisterEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self.instance),
            object_id=self.instance.pk,
        ).first()
        if registry_entry:
            for field_name in self.registry_fields:
                self.initial[f"biological_agent_{field_name}"] = getattr(
                    registry_entry, field_name
                )

    def clean(self):
        cleaned_data = super().clean()

        # Validate the biological agent register entry fields and create/update the registry entry
        registry_entry = BiologicalAgentRegisterEntry(
            **{
                field_name: cleaned_data.get(f"biological_agent_{field_name}")
                for field_name in self.registry_fields
            }
        )

        try:
            registry_entry.full_clean(
                exclude=["content_type", "object_id"]
                + [
                    field_name
                    for field_name in type(self).registry_fields
                    if field_name not in self.registry_fields
                    or f"biological_agent_{field_name}" not in cleaned_data
                ]
            )
        except ValidationError as error:
            # Handle validation errors for the biological agent register entry fields
            # and add them to the form's errors
            for field_name, messages in error.message_dict.items():
                form_field_name = f"biological_agent_{field_name}"
                if form_field_name in self.fields:
                    self.add_error(form_field_name, messages)
                else:
                    self.add_error(None, messages)

        return cleaned_data


class FormSetForBiologicalAgentRegistryFields(BaseInlineFormSet):
    registry_fields = None

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        if self.registry_fields is not None:
            kwargs["registry_fields"] = self.registry_fields
        return kwargs

    def save_registry_entry(self, form, instance):
        """
        Save or update the BiologicalAgentRegisterEntry for the given instance.
        """
        BiologicalAgentRegisterEntry.objects.update_or_create(
            content_type=ContentType.objects.get_for_model(instance),
            object_id=instance.pk,
            defaults={
                field_name: form.cleaned_data[f"biological_agent_{field_name}"]
                for field_name in form.registry_fields
                if f"biological_agent_{field_name}" in form.cleaned_data
            },
        )

    def save_new(self, form, commit=True):
        """
        Save a new instance and create the corresponding BiologicalAgentRegisterEntry.
        """
        instance = super().save_new(form, commit)
        if commit:
            self.save_registry_entry(form, instance)
        return instance

    def save_existing(self, form, instance, commit=True):
        """
        Save an existing instance and update the corresponding BiologicalAgentRegisterEntry.
        """
        instance = super().save_existing(form, instance, commit)
        if commit:
            self.save_registry_entry(form, instance)
        return instance

    def delete_existing(self, obj, commit=True):
        """
        Delete the BiologicalAgentRegisterEntry associated with the given instance.

        Included for completeness, because an inline cannot be deleted.
        """
        if commit:
            BiologicalAgentRegisterEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(obj),
                object_id=obj.pk,
            ).delete()
        super().delete_existing(obj, commit)
