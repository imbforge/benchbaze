import os
from collections import OrderedDict
from urllib.parse import quote as urlquote

from background_task import background
from django import forms
from django.apps import apps
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.contrib.admin.widgets import (
    AdminDateWidget,
    AutocompleteSelect,
    AutocompleteSelectMultiple,
)
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.admin import GenericStackedInline
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db.models import CharField, Q, Value
from django.db.models.functions import Coalesce, NullIf
from django.forms import TextInput
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import re_path, reverse
from django.utils import timezone
from django.utils.html import format_html
from djangoql.admin import DjangoQLSearchMixin
from djangoql.schema import DateTimeField, IntField, StrField
from guardian.admin import GuardedModelAdmin
from guardian.admin import UserManage as GuardianUserManage
from guardian.shortcuts import (
    assign_perm,
    get_users_with_perms,
    remove_perm,
)

from collection.shared.forms import (
    CheckNumberInlineFormSet,
    ComplianceFormset,
    ComplianceInlineForm,
    GmoRegisterEntryInlineFormSet,
    GmoRegisterInlineForm,
)
from collection.storage.models import LocationItem
from common.admin import (
    AddInlineMixin,
    AdminChangeFormWithNavigation,
    ExistingInlineMixin,
    SimpleHistoryWithSummaryAdmin,
    ToggleExistingInlineMixin,
    save_history_fields,
)
from common.model_clone import CustomClonableModelAdmin
from common.search import check_search_length
from compliance.gmo_register.models import GmoRegisterEntry
from compliance.models import (
    BiologicalAgentRegisterEntry,
    SequenceFeature,
    Species,
)
from compliance.models import (
    Project as FormZProject,
)

from .forms import LocationCheckNumberInlineFormSet

User = get_user_model()

################################################
#                Custom classes                #
################################################


class BBGuardianUserManage(GuardianUserManage):
    """Add drop-down menu to select user to whom to
    give additonal permissions"""

    user = forms.ChoiceField(
        choices=[("------", "------")],
        label="User",
        error_messages={"does_not_exist": "This user is not valid"},
    )
    is_permanent = forms.BooleanField(required=False, label="Grant indefinitely?")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.fields["user"].choices = [("------", "------")] + [
                (getattr(u, u.USERNAME_FIELD), u)
                for u in User.objects.filter(
                    groups__name="Regular lab member", is_active=True
                ).order_by("last_name")
            ]
        except Exception:
            # Fallback to the base form behavior if the user queryset cannot
            # be built during tenant/db initialization.
            self.fields["user"].choices = [("------", "------")]


class SortAutocompleteResultsId(admin.ModelAdmin):
    def get_ordering(self, request):
        # Force sorting of autocompletion results to be by ascending id
        if request.path_info == "/autocomplete/":
            return ["id"]
        else:
            return super().get_ordering(request)


@background(schedule=86400)  # Run 24 h after it is called, as "background" process
def delete_obj_perm_after_24h(perm, user_id, obj_id, app_label, model_name):
    """Delete object permession after 24 h"""

    user = User.objects.get(id=user_id)
    obj = apps.get_model(app_label, model_name).objects.get(id=obj_id)

    remove_perm(perm, user, obj)


def rename_info_sheet_save_obj_update_history(obj, new_obj, lab_abbreviation_for_files):
    if obj.info_sheet:
        storage = obj.info_sheet.storage
        old_storage_name = obj.info_sheet.name

        # Determine file extension and build new relative path
        _, ext = os.path.splitext(old_storage_name)
        now = timezone.now().strftime("%Y%m%d_%H%M%S_%f")

        new_storage_name = os.path.join(
            obj._model_upload_to,
            f"{obj._model_abbreviation}{lab_abbreviation_for_files}"
            f"{obj.id}_{now}{ext.lower()}",
        )

        if old_storage_name != new_storage_name:
            # Read existing file
            with storage.open(old_storage_name, "rb") as f:
                content = ContentFile(f.read())

            # Save under new path (Storage creates folders automatically)
            saved_path = storage.save(new_storage_name, content)

            # Update model field and remove old file
            obj.info_sheet.name = saved_path
            storage.delete(old_storage_name)

    # Save the updated model instance
    obj.save()

    # Preserve historical record cleanup logic
    if new_obj:
        obj.history.last().delete()
        history_obj = obj.history.first()
        history_obj.history_type = "+"
        history_obj.save()


class CollectionBaseAdmin(
    DjangoQLSearchMixin,
    SimpleHistoryWithSummaryAdmin,
    AdminChangeFormWithNavigation,
    ToggleExistingInlineMixin,
    CustomClonableModelAdmin,
    admin.ModelAdmin,
):
    list_per_page = 25
    formfield_overrides = {
        CharField: {"widget": TextInput(attrs={"size": "93"})},
    }
    djangoql_completion_enabled_by_default = False
    can_change = False

    def __init__(self, model, admin_site):
        admin.ModelAdmin.__init__(self, model, admin_site)

        self.list_display_links = getattr(model, "_list_display_links", ["id"])
        self.search_fields = getattr(model, "_search_fields", ["id", "name"])
        self.list_display = getattr(model, "_list_display_frozen", []) + getattr(
            model, "_list_display", []
        )
        self.obj_specific_fields = getattr(model, "_obj_specific_fields", [])
        self.obj_unmodifiable_fields = getattr(model, "_obj_unmodifiable_fields", [])
        self.add_view_fieldsets = getattr(model, "_add_view_fieldsets", [])
        self.change_view_fieldsets = getattr(model, "_change_view_fieldsets", [])
        self.show_plasmids_in_model = getattr(model, "_show_plasmids_in_model", False)
        self.is_guarded_model = getattr(model, "_is_guarded_model", False)
        self.set_readonly_fields = getattr(model, "_set_readonly_fields", [])
        self.show_formz = getattr(model, "_show_formz", False)
        self.autocomplete_fields = getattr(model, "_autocomplete_fields", [])
        self.clone_ignore_fields = getattr(model, "_clone_ignore_fields", [])
        self.actions = getattr(model, "_actions", [])

    def save_history_fields(self, form, obj=None):
        obj = obj if obj else self.model.objects.get(pk=form.instance.id)
        history_obj = obj.history.latest()
        save_history_fields(obj, history_obj)
        return obj, history_obj

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)

        return self.save_history_fields(form)

    def add_view(self, request, form_url="", extra_context=None):
        self.fieldsets = self.add_view_fieldsets.copy()
        self.readonly_fields = self.set_readonly_fields + self.obj_unmodifiable_fields

        return super().add_view(request, form_url, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context["snapgene_enabled"] = request.tenant.snapgene_enabled

        return super().change_view(request, object_id, form_url, extra_context)

    def save_formset(self, request, form, formset, change):
        # Check if formset model has created_by field. If so,
        # set it to the request's user for new objects
        if "created_by" in [field.name for field in formset.model._meta.fields]:
            instances = formset.save(commit=False)
            for instance in instances:
                if instance.pk is None:
                    try:
                        instance.created_by
                    except Exception:
                        instance.created_by = request.user

        return super().save_formset(request, form, formset, change)

    def get_search_results(self, request, queryset, search_term):
        """Override default search to enforce distinct and avoid
        duplicates when searching with djangoql"""

        # Ensure that no duplicates are returned ever
        queryset = queryset.distinct()

        return super().get_search_results(request, queryset, search_term)


class CollectionSimpleAdmin(CollectionBaseAdmin):
    def save_model(self, request, obj, form, change):
        rename_doc = False
        new_obj = False

        # New objects
        if obj.pk is None:
            # Don't rely on autoincrement value in DB table
            obj.id = (
                self.model.objects.order_by("-id").first().id + 1
                if self.model.objects.exists()
                else 1
            )

            try:
                obj.created_by
            except Exception:
                obj.created_by = request.user

            if obj.info_sheet:
                rename_doc = True
                new_obj = True
            obj.save()

        # Existing objects
        else:
            saved_obj = self.model.objects.get(pk=obj.pk)

            # Check if info_sheet has been changed
            if obj.info_sheet and obj.info_sheet != saved_obj.info_sheet:
                rename_doc = True
                obj.save_without_historical_record()
            else:
                obj.save()

        # Rename info_sheet
        if rename_doc:
            rename_info_sheet_save_obj_update_history(
                obj, new_obj, request.tenant.lab_abbreviation_for_files
            )

    def change_view(self, request, object_id, form_url="", extra_context=None):
        self.fieldsets = self.change_view_fieldsets.copy()
        self.readonly_fields = self.set_readonly_fields + self.obj_unmodifiable_fields

        return super().change_view(request, object_id, form_url, extra_context)


class CollectionUserProtectionAdmin(CollectionBaseAdmin):
    def save_model(self, request, obj, form, change):
        if obj.pk is None:
            # Don't rely on autoincrement value in DB table
            obj.id = (
                self.model.objects.order_by("-id").first().id + 1
                if self.model.objects.exists()
                else 1
            )

            try:
                obj.created_by
            except Exception:
                obj.created_by = request.user

            obj.save()

            # Approve right away if the request's user is the PI.
            # If not, create an approval record
            if (
                request.user.is_pi
                and request.user.id
                in obj.compliance_projects.all().values_list(
                    "project_leader__id", flat=True
                )
            ):
                original_last_changed_date_time = obj.last_changed_date_time
                obj.created_approval_by_pi = True
                obj.approval_user = request.user
                obj.approval_by_pi_date_time = timezone.now()
                obj.save_without_historical_record()
                self.model.objects.filter(id=obj.pk).update(
                    last_changed_date_time=original_last_changed_date_time
                )
            else:
                obj.approval.create(activity_type="created", activity_user=request.user)

        else:
            # If the disapprove button was clicked, no approval
            # record for the object exists, create one
            if "_disapprove_record" in request.POST:
                if not obj.approval.all().exists():
                    original_last_changed_date_time = obj.last_changed_date_time
                    obj.approval.create(
                        activity_type="changed", activity_user=obj.created_by
                    )
                    obj.last_changed_approval_by_pi = False
                    obj.save_without_historical_record()
                    self.model.objects.filter(id=obj.pk).update(
                        last_changed_date_time=original_last_changed_date_time
                    )
                return

            # Approve right away if the request's user is the principal investigator.
            #  If not, create an approval record
            if (
                request.user.is_pi
                and request.user.id
                in obj.compliance_projects.all().values_list(
                    "project_leader__id", flat=True
                )
            ):
                obj.last_changed_approval_by_pi = True
                if not obj.created_approval_by_pi:
                    obj.created_approval_by_pi = True
                obj.approval_user = request.user
                obj.approval_by_pi_date_time = timezone.now()
                obj.save()

                if obj.approval.all().exists():
                    approval_records = obj.approval.all()
                    approval_records.delete()
            else:
                obj.last_changed_approval_by_pi = False
                obj.approval_user = None
                obj.save()

                # If an approval record for this object does not exist, create one
                if not obj.approval.all().exists():
                    obj.approval.create(
                        activity_type="changed", activity_user=request.user
                    )
                else:
                    # If an approval record for this object exists, check if a message was
                    # sent. If so, update the approval record's edited field
                    approval_obj = obj.approval.all().latest("message_date_time")
                    if approval_obj.message_date_time:
                        if obj.last_changed_date_time > approval_obj.message_date_time:
                            approval_obj.edited = True
                            approval_obj.save()

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.model.objects.get(pk=object_id)
        self.can_change = False
        extra_context = extra_context or {}
        extra_context.update(
            {
                "show_close": True,
                "show_save_and_add_another": False,
                "show_save_and_continue": True,
                "show_save": True,
                "show_obj_permission": False,
                "show_disapprove": (
                    True if request.user.is_approval_manager else False
                ),
                "show_formz": self.show_formz,
            }
        )

        # Set fieldsets
        change_view_fieldsets = self.change_view_fieldsets.copy()
        # For approval view, uncollapse GMO REGISTER section
        if request.GET.get("_approval", "") and self.show_formz:
            compliance_idx = next(
                filter(
                    lambda f: f[1][0] == "GMO REGISTER",
                    enumerate(change_view_fieldsets),
                ),
                None,
            )
            if compliance_idx:
                change_view_fieldsets[compliance_idx[0]][1]["classes"] = tuple()
        self.fieldsets = change_view_fieldsets

        # If available, add plasmids in stocked strain to context
        if self.show_plasmids_in_model and (plasmid_id_list := obj.plasmids_in_model):
            extra_context["plasmid_id_list"] = (
                f"({','.join(str(e) for e in plasmid_id_list)})"
            )

        if request.user == obj.created_by or request.user.is_elevated_user:
            self.can_change = True

            if self.is_guarded_model:
                extra_context.update({"show_obj_permission": True})

        elif self.is_guarded_model and request.user.has_perm(
            f"{self.model._meta.app_label}.change_{self.model._meta.model_name}", obj
        ):
            self.can_change = True

        # Read-only fields
        readonly_fields = (
            self.set_readonly_fields
            + self.obj_specific_fields
            + self.obj_unmodifiable_fields
        )
        if self.can_change:
            readonly_fields = self.set_readonly_fields + self.obj_unmodifiable_fields
        self.readonly_fields = readonly_fields

        return super().change_view(request, object_id, form_url, extra_context)

    def response_change(self, request, obj):
        # If the disapprove button is clicked, redirect to the approval
        # record changepage
        if "_disapprove_record" in request.POST:
            msg_dict = {
                "name": self.model._meta.verbose_name,
                "obj": format_html('<a href="{}">{}</a>', urlquote(request.path), obj),
            }
            msg = format_html('The {name} "{obj}" was disapproved.', **msg_dict)
            self.message_user(request, msg, messages.SUCCESS)
            return HttpResponseRedirect(
                reverse(
                    "admin:approval_approval_change",
                    args=(obj.approval.latest("created_date_time").id,),
                )
            )

        return super().response_change(request, obj)


class CustomGuardedModelAdmin(GuardedModelAdmin):
    is_guarded_model = True

    def get_urls(self):
        """
        Extends standard guardian admin model urls with delete url
        """

        urls = super().get_urls()

        info = self.model._meta.app_label, self.model._meta.model_name
        myurls = [
            re_path(
                r"^(?P<object_pk>.+)/permissions/(?P<user_id>\-?\d+)/remove/$",
                view=self.admin_site.admin_view(self.obj_perms_delete),
                name="%s_%s_permissions_delete" % info,
            )
        ]
        urls = myurls + urls

        return urls

    def obj_perms_manage_view(self, request, object_pk):
        """
        Override main guardian object permissions view
        Only for users, not groups
        Assign object-specific change permission to specific users
        Allow permissions to be granted for 24 h
        """

        if not self.has_change_permission(request, None):
            post_url = reverse("admin:index", current_app=self.admin_site.name)
            return redirect(post_url)

        obj = get_object_or_404(self.get_queryset(request), pk=unquote(object_pk))
        users_perms = OrderedDict(
            sorted(
                get_users_with_perms(
                    obj, attach_perms=True, with_group_users=False
                ).items(),
                key=lambda user: getattr(user[0], get_user_model().USERNAME_FIELD),
            )
        )

        if not (request.user == obj.created_by or request.user.is_elevated_user):
            raise PermissionDenied()

        if request.method == "POST" and "submit_manage_user" in request.POST:
            user_form = self.get_obj_perms_user_select_form(request)(request.POST)
            if user_form.is_valid():
                perm = (
                    f"{self.model._meta.app_label}.change_{self.model._meta.model_name}"
                )
                user = User.objects.get(**{User.USERNAME_FIELD: request.POST["user"]})
                assign_perm(perm, user, obj)
                self.message_user(request, "Permissions saved.", messages.SUCCESS)

                # If "Grant indefinitely" not selected remove permission after 24 h
                if not request.POST.get("is_permanent", False):
                    delete_obj_perm_after_24h(
                        perm, user.id, obj.id, obj._meta.app_label, obj._meta.model_name
                    )

                return HttpResponseRedirect(".")
        else:
            user_form = self.get_obj_perms_user_select_form(request)()

        context = self.get_obj_perms_base_context(request, obj)
        context["users_perms"] = users_perms
        context["user_form"] = user_form

        # https://github.com/django/django/commit/cf1f36bb6eb34fafe6c224003ad585a647f6117b
        request.current_app = self.admin_site.name

        return render(request, self.get_obj_perms_manage_template(), context)

    def obj_perms_manage_user_view(self, request, object_pk, user_id):
        """
        Forbid using this view
        """

        raise PermissionDenied

    def get_obj_perms_user_select_form(self, request):
        """
        Returns form class for selecting a user for permissions management.
        By default :form:`GuardianUserManage` is returned.
        """

        return BBGuardianUserManage

    def obj_perms_delete(self, request, object_pk, user_id):
        """Delete object permission for a user"""

        user = get_object_or_404(get_user_model(), pk=user_id)
        obj = get_object_or_404(self.get_queryset(request), pk=object_pk)

        remove_perm(
            f"{self.model._meta.app_label}.change_{self.model._meta.model_name}",
            user,
            obj,
        )
        self.message_user(request, "Permission removed.", messages.SUCCESS)

        return HttpResponseRedirect("../..")


class OptionalChoiceWidget(forms.MultiWidget):
    """Adjusted from https://stackoverflow.com/questions/24783275"""

    def decompress(self, value):
        # This works only if choice == value of a choice

        # For existing object
        if value:
            if value in [x[0] for x in self.widgets[0].choices]:
                # Set dropdown to choice
                return [value, ""]
            else:
                # Set dropdown to blank and free text field to stored value
                return ["", value]

        # Default for new object
        return ["", ""]


class OptionalChoiceField(forms.MultiValueField):
    def __init__(self, choices, max_length=80, *args, **kwargs):
        # Set the two fields as not required, but enforce that,
        # at least, one is set in compress

        required = kwargs.pop("required", False)
        choices = choices + [("", "Other")]

        fields = (
            forms.ChoiceField(choices=choices, required=False),
            forms.CharField(
                required=False,
                widget=forms.TextInput(attrs={"style": "margin-left: 5px;"}),
            ),
        )

        self.widget = OptionalChoiceWidget(widgets=[f.widget for f in fields])

        # require_all_fields=False: otherwise, since each sub-field is itself
        # not required, Django raises "required" whenever only one of the two
        # is filled in, before compress() ever gets a chance to combine them
        super().__init__(
            required=required, fields=fields, require_all_fields=False, *args, **kwargs
        )

    def compress(self, data_list):
        # Return the choicefield value if selected or charfield value
        # If both are empty, raise exception

        if not data_list:
            raise forms.ValidationError("Either a choice or a custom value is required")
        return data_list[0] or data_list[1]


################################################
#             Custom search options             #
################################################


class FieldType(StrField):
    name = "type"
    suggest_options = True

    def get_lookup_name(self):
        return "typ_e"

    def _field_choices(self):
        return self.model._meta.get_field("typ_e").choices


class FieldUse(StrField):
    name = "use"

    def get_lookup_name(self):
        return "us_e"


class FieldLocation(StrField):
    name = "location"

    def get_lookup_name(self):
        return "l_ocation"


class FieldApplication(StrField):
    name = "application"

    def get_lookup_name(self):
        return "a_pplication"


class FieldCreated(DateTimeField):
    name = "created_timestamp"

    def get_lookup_name(self):
        return "created_date_time"


class FieldLastChanged(DateTimeField):
    name = "last_changed_timestamp"

    def get_lookup_name(self):
        return "last_changed_date_time"


class FieldIntegratedPlasmidM2M(IntField):
    name = "integrated_plasmids_id"

    def get_lookup_name(self):
        return "integrated_plasmids__id"


class FieldCassettePlasmidM2M(IntField):
    name = "cassette_plasmids_id"

    def get_lookup_name(self):
        return "cassette_plasmids__id"


class FieldEpisomalPlasmidM2M(IntField):
    name = "episomal_plasmids_id"

    def get_lookup_name(self):
        return "episomal_plasmids__id"


class FieldFormZProject(StrField):
    name = "compliance_projects_title"
    suggest_options = True

    def get_options(self, search):
        return FormZProject.objects.all().values_list("short_title", flat=True)

    def get_lookup_name(self):
        return "compliance_projects__short_title"


class FieldSpecies(StrField):
    def __init__(self, field_name, show_for_model, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = field_name
        self.show_for_model = show_for_model

    suggest_options = True
    limit_options = 20

    def get_options(self, search):
        if default_option := check_search_length(search):
            return default_option

        # Build a unified name for species search, prioritizing latin_name,
        # then common_name
        options = list(
            Species.objects.filter(**{self.show_for_model: True})
            .annotate(
                unified_name=Coalesce(
                    NullIf("latin_name", Value("")),
                    NullIf("common_name", Value("")),
                    Value(""),
                    output_field=CharField(),
                )
            )
            .filter(unified_name__icontains=search)
            .values_list("unified_name", flat=True)
            .distinct()
            .order_by("unified_name")[: self.limit_options + 1]
        )
        options = [option for option in options if option]

        if len(options) > self.limit_options:
            return options[: self.limit_options] + ["..."]
        return options

    def get_lookup_name(self):
        return f"{self.name}__latin_name"

    def get_lookup(self, path, operator, value):
        op, invert = self.get_operator(operator)
        value = self.get_lookup_value(value)

        # Build lookup for both latin_name and common_name fields
        base = "__".join(path + [self.name])
        latin_lookup = f"{base}__latin_name{op}"
        common_lookup = f"{base}__common_name{op}"

        lookup = Q(**{latin_lookup: value}) | Q(**{common_lookup: value})

        return ~lookup if invert else lookup


class FieldParent1(IntField):
    name = "parent_1_id"

    def get_lookup_name(self):
        return "parent_1__id"


class FieldParent2(IntField):
    name = "parent_2_id"

    def get_lookup_name(self):
        return "parent_2__id"


class FieldSequenceFeature(StrField):
    name = "sequence_features_name"
    suggest_options = True
    limit_options = 20

    def get_options(self, search):
        if default_option := check_search_length(search):
            return default_option

        options = list(
            SequenceFeature.objects.filter(name__icontains=search).values_list(
                "name", flat=True
            )[: self.limit_options + 1]
        )

        if len(options) > self.limit_options:
            return options[: self.limit_options] + ["..."]
        return options

    def get_lookup_name(self):
        return "sequence_features__name"


class LocationInlineBaseMixin(GenericStackedInline):
    """Base inline to view/add item locations"""

    model = LocationItem
    template = "admin/tabular.html"
    ordering = ["location__level"]
    extra = 0
    verbose_name = "location"

    def formfield_for_dbfield(self, db_field, **kwargs):
        """Make box and coordinate fields smaller"""
        field_names = ["box", "coordinate"]

        field = super().formfield_for_dbfield(db_field, **kwargs)
        if db_field.name in field_names:
            field.widget.attrs["style"] = "width: 5em;"
        return field

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        """Include only locations linked to the parent model"""

        if db_field.name == "location":
            # Get all active locations for this model
            kwargs["queryset"] = self.parent_model.get_model_locations().filter(
                active=True
            )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class LocationInline(LocationInlineBaseMixin, ExistingInlineMixin):
    """Inline to view item locations"""

    verbose_name_plural = "Existing locations"

    def get_readonly_fields(self, request, obj=...):
        self.readonly_fields = ["location", "box", "coordinate", "comment"]

        # Only allow editing of locations if user is creator, elevated user,
        # or has change permission for the object
        if (
            request.user == obj.created_by
            or request.user.is_elevated_user
            or request.user.has_perm(
                f"{obj._meta.app_label}.change_{obj._meta.model_name}",
                obj,
            )
        ):
            self.readonly_fields = []

        return super().get_readonly_fields(request, obj)

    def get_formset(self, request, obj=None, **kwargs):
        """Show inline uncollapsed only if locations exist"""

        self.classes = []

        if obj is not None and not obj.locations.exists():
            self.classes = ["collapse"]

        return super().get_formset(request, obj, **kwargs)


class AddLocationInline(LocationInlineBaseMixin, AddInlineMixin):
    """Inline to add new item locations"""

    verbose_name_plural = "New locations"
    formset = LocationCheckNumberInlineFormSet

    def get_queryset(self, request):
        """For a clone view, return standard queryset"""

        self.classes = []

        # If clone view, return standard queryset, not empty one
        if request.resolver_match.view_name.endswith("_clone"):
            return LocationInlineBaseMixin.get_queryset(self, request)

        # This returns empty queryset for add inline
        return super().get_queryset(request)


class BiologicalAgentRegisterEntryInline(GenericStackedInline):
    model = BiologicalAgentRegisterEntry
    formset = CheckNumberInlineFormSet
    extra = 1
    min_num = 1
    max_num = 1
    can_delete = False
    template = "admin/inline_stacked_wo_title.html"
    fields = [
        "agent_category",
        "infectious",
        "sensitizing",
        "toxic",
        "risk_group",
    ]
    verbose_name = "Biological agent register"
    verbose_name_plural = "Biological agent register"

    def get_fields(self, request, obj=None):
        """Get the fields from the parent model _bioagent_register_entry_fields if defined,
        otherwise use the default fields"""

        parent = obj if obj is not None else self.parent_model
        return getattr(parent, "_bioagent_register_entry_fields", self.fields)

    def get_formset(self, request, obj=..., **kwargs):
        """For new objects, show the inline uncollapsed.
        For existing objects, collapse the inline if no entry exists."""

        self.classes = [] if obj is None else ["collapse"]

        formset = super().get_formset(request, obj, **kwargs)

        if "agent_category" in formset.form.base_fields:
            formset.form.base_fields["agent_category"].initial = getattr(
                self.parent_model, "_bioagent_register_entry_default_category", ""
            )
        if "infectious" in formset.form.base_fields:
            formset.form.base_fields["infectious"].initial = "-"

        return formset

    def get_readonly_fields(self, request, obj=None):
        """Make fields read-only if user is not elevated or creator"""

        if obj is None or (
            request.user == obj.created_by
            or request.user.is_elevated_user
            or request.user.has_perm(
                f"{obj._meta.app_label}.change_{obj._meta.model_name}",
                obj,
            )
        ):
            return []

        return getattr(obj, "_bioagent_register_entry_fields", self.fields)


class ComplianceRelatedInlineAdminMixin(admin.TabularInline):
    """Inline to view/add biological agent register entry fields in a tabular format"""

    form = ComplianceInlineForm
    formset = ComplianceFormset
    template = "admin/collection/tabular_inline_compliance.html"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Get fields to show from the models themselves
        self.biological_agent_fields = getattr(
            self.parent_model, "_bioagent_register_entry_fields", []
        )
        self.gmo_fields = getattr(self.model, "_gmo_register_entry_fields", [])

    def get_biological_agent_fields(self):
        """Get the biological agent register fields from the parent model"""
        return self.biological_agent_fields

    def get_gmo_fields(self):
        """Get the GMO register fields from the parent model"""
        return self.gmo_fields

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)

        # Set the biological agent register and GMO register fields for the formset
        formset.biological_agent_register_fields = tuple(
            self.get_biological_agent_fields()
        )
        formset.gmo_register_fields = tuple(self.get_gmo_fields())

        # Set initial values for the biological agent register fields
        if "biological_agent_agent_category" in formset.form.base_fields:
            formset.form.base_fields[
                "biological_agent_agent_category"
            ].initial = getattr(
                self.parent_model, "_bioagent_register_entry_default_category", ""
            )
        if "biological_agent_infectious" in formset.form.base_fields:
            formset.form.base_fields["biological_agent_infectious"].initial = "-"

        # Set autocomplete widgets for foreign key and many-to-many fields in the GMO register
        for field_name in self.get_gmo_fields():
            form_field_name = f"gmo_{field_name}"
            if form_field_name not in formset.form.base_fields:
                continue

            model_field = GmoRegisterEntry._meta.get_field(field_name)
            if model_field.many_to_many:
                formset.form.base_fields[
                    form_field_name
                ].widget = AutocompleteSelectMultiple(
                    model_field,
                    self.admin_site,
                )
            elif model_field.is_relation:
                formset.form.base_fields[form_field_name].widget = AutocompleteSelect(
                    model_field,
                    self.admin_site,
                )
            elif model_field.get_internal_type() == "DateField":
                form_field = formset.form.base_fields[form_field_name]
                form_field.widget = AdminDateWidget()
                form_field.widget.is_required = form_field.required

        return formset

    def get_fieldsets(self, request, obj=None):
        """Get the fieldsets for the inline, including the biological agent register fields"""

        return (
            (
                None,
                {"fields": self.get_fields(request, obj)},
            ),
            (
                "GMO register",
                {
                    "fields": tuple(f"gmo_{field}" for field in self.get_gmo_fields()),
                },
            ),
            (
                "Biological agent register",
                {
                    "fields": tuple(
                        f"biological_agent_{field}"
                        for field in self.get_biological_agent_fields()
                    ),
                },
            ),
        )


class GmoRegisterEntryInline(GenericStackedInline):
    model = GmoRegisterEntry
    form = GmoRegisterInlineForm
    formset = GmoRegisterEntryInlineFormSet
    extra = 1
    min_num = 1
    max_num = 1
    can_delete = False
    template = "admin/inline_stacked_wo_title.html"
    fields = [
        "projects",
        "risk_group",
        "gentech_methods",
        "zkbs_plasmid",
        "zkbs_cell_line",
        "ecoli_strains",
        "sequence_features",
        "organism_created_date",
        "organism_destroyed_date",
    ]

    autocomplete_fields = [
        "projects",
        "gentech_methods",
        "zkbs_cell_line",
        "zkbs_plasmid",
        "ecoli_strains",
        "sequence_features",
    ]
    verbose_name = "GMO register"
    verbose_name_plural = "GMO register"

    def get_fields(self, request, obj=None):
        """Get the fields from the parent model _gmo_register_entry_fields if defined,
        otherwise use the default fields"""

        parent = obj if obj is not None else self.parent_model
        return getattr(parent, "_gmo_register_entry_fields", self.fields)

    def get_formset(self, request, obj=..., **kwargs):
        """For new objects, show the inline uncollapsed.
        For existing objects, collapse the inline if no entry exists."""

        self.classes = [] if obj is None else ["collapse"]

        formset = super().get_formset(request, obj, **kwargs)

        return formset

    def get_readonly_fields(self, request, obj=None):
        """Make fields read-only if user is not elevated or creator"""

        if obj is None or (
            request.user == obj.created_by
            or request.user.is_elevated_user
            or request.user.has_perm(
                f"{obj._meta.app_label}.change_{obj._meta.model_name}",
                obj,
            )
        ):
            return []

        return getattr(obj, "_gmo_register_entry_fields", self.fields)
