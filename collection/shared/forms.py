from django import forms
from django.contrib.admin.widgets import AdminFileWidget
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet
from django.contrib.contenttypes.models import ContentType
from django.forms import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils.html import format_html

from compliance.models import BiologicalAgentRegisterEntry, GmoRegisterEntry


class GmoRegisterInlineForm(forms.ModelForm):
    class Meta:
        model = GmoRegisterEntry
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        # Extract any initial values for the fields from kwargs and remove them from kwargs
        field_initials = {
            key.removesuffix("_initial"): kwargs.pop(key)
            for key in tuple(kwargs)
            if key.endswith("_initial")
        }
        super().__init__(*args, **kwargs)

        for field_name, initial in field_initials.items():
            if initial is not None and field_name in self.fields:
                self.initial.setdefault(field_name, initial)


class CheckNumberInlineFormSet(BaseGenericInlineFormSet):
    """Formset to ensure that at least one form is filled in"""

    validate_min = True
    default_error_messages = {"too_few_forms": "An entry is required."}


class GmoRegisterEntryInlineFormSet(CheckNumberInlineFormSet):
    form_initials = None

    def get_form_kwargs(self, index):
        """Pass initial values to the GMO register entry form."""
        kwargs = super().get_form_kwargs(index)
        for field_name, initial in (self.form_initials or {}).items():
            kwargs[f"{field_name}_initial"] = initial
        return kwargs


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


class ComplianceInlineForm(forms.ModelForm):
    """Form for inline formsets that include fields from the biological agent and GMO register"""

    biological_agent_register_fields = (
        "infectious",
        "agent_category",
        "sensitizing",
        "toxic",
        "risk_group",
    )
    gmo_register_fields = (
        "projects",
        "risk_group",
        "gentech_methods",
        "zkbs_plasmid",
        "zkbs_cell_line",
        "ecoli_strains",
        "sequence_features",
        "organism_created_date",
        "organism_destroyed_date",
    )

    # Biological agent register entry fields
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

    # GMO register entry fields
    gmo_projects = GmoRegisterEntry._meta.get_field("projects").formfield()
    gmo_risk_group = GmoRegisterEntry._meta.get_field("risk_group").formfield()
    gmo_gentech_methods = GmoRegisterEntry._meta.get_field(
        "gentech_methods"
    ).formfield()
    gmo_zkbs_plasmid = GmoRegisterEntry._meta.get_field("zkbs_plasmid").formfield()
    gmo_zkbs_cell_line = GmoRegisterEntry._meta.get_field("zkbs_cell_line").formfield()
    gmo_ecoli_strains = GmoRegisterEntry._meta.get_field("ecoli_strains").formfield()
    gmo_sequence_features = GmoRegisterEntry._meta.get_field(
        "sequence_features"
    ).formfield()
    gmo_organism_created_date = GmoRegisterEntry._meta.get_field(
        "organism_created_date"
    ).formfield()
    gmo_organism_destroyed_date = GmoRegisterEntry._meta.get_field(
        "organism_destroyed_date"
    ).formfield()

    def __init__(
        self,
        *args,
        biological_agent_register_fields=None,
        gmo_register_fields=None,
        **kwargs,
    ):
        field_initials = {
            key.removesuffix("_initial"): kwargs.pop(key)
            for key in tuple(kwargs)
            if key.endswith("_initial")
        }
        super().__init__(*args, **kwargs)

        # Only keep the register fields the inline displays; hidden required
        # fields would otherwise fail validation without any visible error
        if biological_agent_register_fields is not None:
            self.biological_agent_register_fields = tuple(
                biological_agent_register_fields
            )
            for field_name in type(self).biological_agent_register_fields:
                if field_name not in self.biological_agent_register_fields:
                    self.fields.pop(f"biological_agent_{field_name}", None)
        if gmo_register_fields is not None:
            self.gmo_register_fields = tuple(gmo_register_fields)
            for field_name in type(self).gmo_register_fields:
                if field_name not in self.gmo_register_fields:
                    self.fields.pop(f"gmo_{field_name}", None)

        for field_name, initial in field_initials.items():
            if initial is not None and field_name in self.fields:
                self.initial.setdefault(field_name, initial)

        if not self.instance.pk:
            return

        # Pre-populate fields if a register entry exists for this instance
        register_entry = BiologicalAgentRegisterEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self.instance),
            object_id=self.instance.pk,
        ).first()
        if register_entry:
            for field_name in self.biological_agent_register_fields:
                self.initial[f"biological_agent_{field_name}"] = getattr(
                    register_entry, field_name
                )

        gmo_register_entry = GmoRegisterEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self.instance),
            object_id=self.instance.pk,
        ).first()
        if gmo_register_entry:
            for field_name in self.gmo_register_fields:
                value = getattr(gmo_register_entry, field_name)
                if GmoRegisterEntry._meta.get_field(field_name).many_to_many:
                    value = value.all()
                self.initial[f"gmo_{field_name}"] = value

    def clean(self):
        cleaned_data = super().clean()

        # Validate the entry fields and create/update the register entry
        register_entry = BiologicalAgentRegisterEntry(
            **{
                field_name: cleaned_data.get(f"biological_agent_{field_name}")
                for field_name in self.biological_agent_register_fields
            }
        )

        try:
            register_entry.full_clean(
                exclude=["content_type", "object_id"]
                + [
                    field_name
                    for field_name in type(self).biological_agent_register_fields
                    if field_name not in self.biological_agent_register_fields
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

        gmo_register_entry = GmoRegisterEntry(
            **{
                field_name: cleaned_data.get(f"gmo_{field_name}")
                for field_name in self.gmo_register_fields
                if not GmoRegisterEntry._meta.get_field(field_name).many_to_many
            }
        )

        try:
            gmo_register_entry.full_clean(
                exclude=["content_type", "object_id"]
                + [
                    field_name
                    for field_name in type(self).gmo_register_fields
                    if field_name not in self.gmo_register_fields
                    or f"gmo_{field_name}" not in cleaned_data
                ]
            )
        except ValidationError as error:
            for field_name, messages in error.message_dict.items():
                form_field_name = f"gmo_{field_name}"
                if form_field_name in self.fields:
                    self.add_error(form_field_name, messages)
                else:
                    self.add_error(None, messages)

        return cleaned_data


class ComplianceFormset(BaseInlineFormSet):
    """Formset for inline formsets that include fields from the biological agent and GMO register"""

    biological_agent_register_fields = None
    gmo_register_fields = None
    form_initials = None

    @staticmethod
    def biological_agent_register_fields_changed(form, prefix, field_names):
        changed_fields = set(form.changed_data)
        return any(
            f"{prefix}{field_name}" in changed_fields for field_name in field_names
        )

    @staticmethod
    def gmo_register_fields_changed(form, prefix, field_names):
        changed_fields = set(form.changed_data)
        return any(
            f"{prefix}{field_name}" in changed_fields for field_name in field_names
        )

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)

        # Pass register fields to the form if they are set on the formset
        if self.biological_agent_register_fields is not None:
            kwargs["biological_agent_register_fields"] = (
                self.biological_agent_register_fields
            )
        if self.gmo_register_fields is not None:
            kwargs["gmo_register_fields"] = self.gmo_register_fields
        for field_name, initial in (self.form_initials or {}).items():
            kwargs[f"{field_name}_initial"] = initial
        return kwargs

    def save_biological_agent_register_entry(self, form, instance):
        """
        Save or update the BiologicalAgentRegisterEntry for the given instance.
        """

        # Only save if any of the biological_agent_register_fields have changed
        if not self.biological_agent_register_fields_changed(
            form, "biological_agent_", form.biological_agent_register_fields
        ):
            return

        BiologicalAgentRegisterEntry.objects.update_or_create(
            content_type=ContentType.objects.get_for_model(instance),
            object_id=instance.pk,
            defaults={
                field_name: form.cleaned_data[f"biological_agent_{field_name}"]
                for field_name in form.biological_agent_register_fields
                if f"biological_agent_{field_name}" in form.cleaned_data
            },
        )

    def save_gmo_register_entry(self, form, instance):
        """
        Save or update the GmoRegisterEntry for the given instance.
        """

        # Only save if any of the gmo_register_fields have changed
        if not form.gmo_register_fields or not self.gmo_register_fields_changed(
            form, "gmo_", form.gmo_register_fields
        ):
            return

        # Store non-m2m, scalar, fields in a dict
        scalar_defaults = {
            field_name: form.cleaned_data[f"gmo_{field_name}"]
            for field_name in form.gmo_register_fields
            if f"gmo_{field_name}" in form.cleaned_data
            and not GmoRegisterEntry._meta.get_field(field_name).many_to_many
        }
        register_entry, _ = GmoRegisterEntry.objects.update_or_create(
            content_type=ContentType.objects.get_for_model(instance),
            object_id=instance.pk,
            defaults=scalar_defaults,
        )

        # Set m2m fields for GmoRegisterEntry
        for field_name in form.gmo_register_fields:
            if (
                f"gmo_{field_name}" in form.cleaned_data
                and GmoRegisterEntry._meta.get_field(field_name).many_to_many
            ):
                getattr(register_entry, field_name).set(
                    form.cleaned_data[f"gmo_{field_name}"]
                )

    def save_new(self, form, commit=True):
        """
        Save a new instance and create the corresponding BiologicalAgentRegisterEntry/GmoRegisterEntry.
        """
        instance = super().save_new(form, commit)
        if commit:
            self.save_biological_agent_register_entry(form, instance)
            self.save_gmo_register_entry(form, instance)
        return instance

    def save_existing(self, form, instance, commit=True):
        """
        Save an existing instance and update the corresponding BiologicalAgentRegisterEntry/GmoRegisterEntry.
        """
        instance = super().save_existing(form, instance, commit)
        if commit:
            self.save_biological_agent_register_entry(form, instance)
            self.save_gmo_register_entry(form, instance)
        return instance

    def delete_existing(self, obj, commit=True):
        """
        Delete the BiologicalAgentRegisterEntry/GmoRegisterEntry associated with the given instance.

        Included for completeness, because an inline cannot be deleted.
        """
        if commit:
            BiologicalAgentRegisterEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(obj),
                object_id=obj.pk,
            ).delete()
            GmoRegisterEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(obj),
                object_id=obj.pk,
            ).delete()
        super().delete_existing(obj, commit)
