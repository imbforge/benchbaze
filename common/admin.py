from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import path
from django.utils.encoding import force_str
from django.utils.safestring import mark_safe
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from simple_history.admin import SimpleHistoryAdmin

GROUPS = [
    settings.GUEST_GROUP,
    settings.REGULAR_LAB_MEMBER_GROUP,
    settings.ORDER_MANAGER_GROUP,
    settings.LAB_MANAGER_GROUP,
    settings.PAST_MEMBER_GROUP,
]
User = get_user_model()


class OwnUserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "first_name",
        "last_name",
        "is_active",
        "get_user_groups",
    )
    critical_groups = None
    search_fields = ["last_name", "first_name"]
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2"),
            },
        ),
    )

    @admin.display(description="Name", ordering="last_name")
    def full_name(self, instance):
        return instance.get_full_name()

    def save_model(self, request, obj, form, change):
        # Set is_active and is_staff to True for newly created users
        if obj.pk is None:
            obj.username = (
                obj.username if obj.username else obj.email.split("@")[0].lower()
            )
            obj.is_active = True
            obj.is_staff = True
            obj.save()
        else:
            # If somebody tries to save a user for which it cannot see some of its groups,
            # save these groups to critical_groups and add them back to the user in save_related
            if request.user.is_superuser or request.user.is_pi:
                self.critical_groups = []
            else:
                old_user = User.objects.get(id=obj.pk)
                critical_groups = old_user.groups.exclude(name__in=GROUPS)
                self.critical_groups = list(critical_groups)

            obj.save()

        # Do not allow more than one PI, if somebody tries to save a user as PI while
        # another PI already exists, remove the PI status from the other user
        if (
            obj.is_pi
            and User.objects.filter(is_pi=True).exists()
            and obj.id != User.objects.get(is_pi=True).id
        ):
            obj.is_pi = False
            obj.save()

    def save_related(self, request, form, formsets, change):
        """If somebody tries to save a user for which it cannot see some of its groups,
        get these groups from critical_groups and add them back to the user"""

        super().save_related(request, form, formsets, change)

        if self.critical_groups:
            obj = User.objects.get(pk=form.instance.id)
            for g in self.critical_groups:
                obj.groups.add(g)

    def get_readonly_fields(self, request, obj=None):
        """Override default get_readonly_fields to define user-specific read-only fields"""

        if obj:
            if request.user.is_superuser or request.user.is_pi:
                return ["oidc_id"]
            else:
                if obj.is_superuser or obj.is_pi:
                    return [
                        "groups",
                        "user_permissions",
                        "is_active",
                        "is_staff",
                        "username",
                        "password",
                        "first_name",
                        "last_name",
                        "email",
                        "is_superuser",
                        "is_pi",
                        "is_system_user",
                        "oidc_id",
                    ]
                else:
                    return []
        else:
            return []

    def change_view(self, request, object_id, extra_context=None):
        """Override default change_view to show only desired fields"""

        extra_context = extra_context or {}

        if request.user.is_superuser:
            self.fieldsets = (
                (None, {"fields": ("email", "username", "password")}),
                (
                    _("Personal info"),
                    {"fields": ("first_name", "last_name", "oidc_id")},
                ),
                (
                    _("Permissions"),
                    {
                        "fields": (
                            "is_active",
                            "is_staff",
                            "is_superuser",
                            "is_pi",
                            "is_system_user",
                            "groups",
                            "user_permissions",
                        ),
                    },
                ),
            )
        elif request.user.is_pi:
            self.fieldsets = (
                (None, {"fields": ("email", "password")}),
                (
                    _("Personal info"),
                    {
                        "fields": (
                            "first_name",
                            "last_name",
                        )
                    },
                ),
                (
                    _("Permissions"),
                    {
                        "fields": (
                            "is_active",
                            "is_pi",
                            "groups",
                        ),
                    },
                ),
            )
        elif request.user.has_perm("common.change_user"):
            obj = self.model.objects.get(id=object_id)
            user_fields = (
                ("email", "password") if obj.has_usable_password() else ("email",)
            )
            self.fieldsets = (
                (None, {"fields": user_fields}),
                (
                    _("Personal info"),
                    {
                        "fields": (
                            "first_name",
                            "last_name",
                        )
                    },
                ),
                (
                    _("Permissions"),
                    {
                        "fields": (
                            "is_active",
                            "is_pi",
                            "groups",
                        ),
                    },
                ),
            )
        else:
            self.fieldsets = (
                (None, {"fields": ("email",)}),
                (
                    _("Personal info"),
                    {
                        "fields": (
                            "first_name",
                            "last_name",
                        )
                    },
                ),
                (
                    _("Permissions"),
                    {
                        "fields": (
                            "is_active",
                            "is_pi",
                            "groups",
                        ),
                    },
                ),
            )

        return super().change_view(request, object_id, extra_context=extra_context)

    def get_queryset(self, request):
        # Show superusers only for superusers
        # Also do not show system users

        qs = super().get_queryset(request)

        if not request.user.is_superuser:
            return qs.exclude(is_superuser=True).exclude(is_system_user=True)

        return qs

    @admin.display(description="Groups")
    def get_user_groups(self, instance):
        """Pass a user's group membership to a custom column"""

        return ", ".join(instance.groups.values_list("name", flat=True))

    def user_pretty_name(self):
        """Create a pretty name for a user to be shown as its unicode attribute"""

        if self.first_name:
            return f"{self.first_name[0].upper()}. {self.last_name.title()}"
        else:
            return self.username

    User.__str__ = user_pretty_name

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        """Show important groups only to superusers and principal investigators"""

        from django.contrib.auth.models import Group

        if db_field.name == "groups":
            if request.user.is_superuser or request.user.is_pi:
                kwargs["queryset"] = Group.objects.all()
            else:
                kwargs["queryset"] = Group.objects.filter(name__in=GROUPS)
        return super().formfield_for_manytomany(db_field, request, **kwargs)


class SimpleHistoryWithSummaryAdmin(SimpleHistoryAdmin):
    object_history_template = "admin/object_history_with_change_summary.html"
    history_array_fields = {}

    def history_view(self, request, object_id, extra_context=None):
        """The 'history' admin view for this model."""

        request.current_app = self.admin_site.name
        model = self.model
        opts = model._meta
        app_label = opts.app_label
        pk_name = opts.pk.attname
        history = getattr(model, model._meta.simple_history_manager_attribute)
        object_id = unquote(object_id)
        action_list = history.filter(**{pk_name: object_id})

        # If no history was found, see whether this object even exists
        try:
            obj = self.get_queryset(request).get(**{pk_name: object_id})
        except model.DoesNotExist:
            try:
                obj = action_list.latest("history_date").instance
            except action_list.model.DoesNotExist:
                raise Http404

        context = self.admin_site.each_context(request)
        context.update(
            {
                "title": _("Change history: %s") % force_str(obj),
                "action_list": action_list,
                "module_name": capfirst(force_str(opts.verbose_name_plural)),
                "object": obj,
                "root_path": getattr(self.admin_site, "root_path", None),
                "app_label": app_label,
                "opts": opts,
                "is_popup": "_popup" in request.GET,
            }
        )
        context.update(extra_context or {})
        extra_kwargs = {}

        return render(request, self.object_history_template, context, **extra_kwargs)


class AdminChangeFormWithNavigation(admin.ModelAdmin):
    def get_urls(self):
        """
        Add navigation url
        """

        urls = super().get_urls()

        urls = [path("<path:object_id>/navigation/", view=self.navigation)] + urls

        return urls

    def navigation(self, request, *args, **kwargs):
        """Return previous or next record, if available"""

        direction = request.GET.get("direction", None)
        obj_redirect_id = None
        if direction:
            obj_id = int(kwargs["object_id"])
            try:
                if direction.endswith("next"):
                    obj_redirect_id = (
                        self.model.objects.filter(id__gt=obj_id)
                        .order_by("id")
                        .first()
                        .id
                    )
                else:
                    obj_redirect_id = (
                        self.model.objects.filter(id__lt=obj_id)
                        .order_by("-id")
                        .first()
                        .id
                    )
            except Exception:
                pass

        return JsonResponse({"id": obj_redirect_id})


class ExistingInlineMixin(admin.TabularInline):
    """Inline to view existing ForeignKey"""

    clone_ignore = True
    _inline_type = "existing"

    def has_add_permission(self, request, obj):
        return False


class DocFileInlineMixin(ExistingInlineMixin):
    """Inline to view existing documents"""

    verbose_name_plural = "Existing docs"
    extra = 0
    fields = ["description", "get_doc_short_name", "comment", "created_date_time"]
    readonly_fields = [
        "description",
        "get_doc_short_name",
        "comment",
        "created_date_time",
    ]

    def get_formset(self, request, obj=None, **kwargs):
        """Show the inline expanded only when related documents exist."""
        self.classes = ["collapse"]

        parent_field_name = getattr(self.model, "_mixin_props", {}).get(
            "parent_field_name"
        )

        if (
            obj is not None
            and parent_field_name
            and self.model.objects.filter(**{parent_field_name: obj}).exists()
        ):
            self.classes = []

        return super().get_formset(request, obj, **kwargs)

    @admin.display(description="Document")
    def get_doc_short_name(self, instance):
        if instance.name and instance.name.name.endswith("pdf"):
            return mark_safe(
                f'<a class="magnific-popup-iframe-pdflink" href="{instance.name.url}" '
                'target="_blank" rel="noopener noreferrer">View PDF</a>'
            )
        return mark_safe(f'<a href="{instance.name.url}">Download</a>')


class AddInlineMixin(admin.TabularInline):
    """Inline to add new ForeignKey"""

    _inline_type = "add"

    def get_formset(self, request, obj=None, **kwargs):
        self.classes = [] if obj is None else ["collapse"]
        return super().get_formset(request, obj, **kwargs)

    def get_queryset(self, request):
        return self.model.objects.none()

    def has_change_permission(self, request, obj=None):
        return False


class AddDocFileInlineMixin(AddInlineMixin):
    """Inline to add new documents"""

    verbose_name_plural = "New docs"
    extra = 0
    fields = ["description", "name", "comment"]


class ToggleExistingInlineMixin(admin.ModelAdmin):
    def get_inline_instances(self, request, obj=None):
        """
        Show existing object inline only in change view
        Do not allow guests to add, ever
        """

        inline_instances = super().get_inline_instances(request, obj)
        filtered_inline_instances = []
        is_clone_view = request.resolver_match.view_name.endswith("_clone")

        # New objects or clone view, show only add inline
        if not obj or is_clone_view:
            filtered_inline_instances = [
                inline
                for inline in inline_instances
                if getattr(inline, "_inline_type", None) != "existing"
            ]

        # Existing objects or clone view
        else:
            for inline in inline_instances:
                # Always show existing docs
                if getattr(inline, "_inline_type", None) == "existing":
                    filtered_inline_instances.append(inline)
                else:
                    # Do not allow guests to add, ever
                    if not request.user.is_guest:
                        filtered_inline_instances.append(inline)

        return filtered_inline_instances

    # def get_formsets_with_inlines(self, request, obj=None):
    #     """Remove DocInline from add/change form if user who
    #     created a  object is not the request user a lab manager
    #     or a superuser"""

    #     # New objects
    #     if not obj:
    #         for inline in self.get_inline_instances(request, obj):
    #             # Do not show DocFileInlineMixin for new objetcs
    #             if inline.verbose_name_plural == 'Existing docs':
    #                 continue
    #             else:
    #                 yield inline.get_formset(request, obj), inline

    #     # Existing objects
    #     else:
    #         for inline in self.get_inline_instances(request, obj):
    #             # Always show existing docs
    #             if inline.verbose_name_plural == 'Existing docs':
    #                 yield inline.get_formset(request, obj), inline
    #             else:
    #                 # Do not allow guests to add docs, ever
    #                 if not request.user.groups.filter(name='Guest').exists():
    #                     yield inline.get_formset(request, obj), inline


def _resolve_m2m_manager(obj, history_field_name, model_ref):
    """Return the related manager for a history_* field, or None if unavailable.
    Try different names to account for different ways of defining the M2M relationship.
    """

    base_attr = history_field_name.removeprefix("history_")

    # Get the related objects for the M2M field.

    # First, try to get the manager directly from the object using the base attribute
    manager = getattr(obj, base_attr, None)
    if manager is not None and hasattr(manager, "all"):
        return manager

    # If the manager is not directly available, try to resolve the model reference
    model_cls = apps.get_model(model_ref) if isinstance(model_ref, str) else model_ref
    if model_cls is None:
        return None

    # If the manager is still not available, try to get it from the reverse relation
    reverse_attr = f"{model_cls._meta.model_name}_set"
    manager = getattr(obj, reverse_attr, None)
    return manager if manager is not None and hasattr(manager, "all") else None


def _get_related_ids(obj, m2m_manager):
    """Fetch sorted unique IDs from the related manager or its through table."""

    through_model = getattr(m2m_manager, "through", None)
    if through_model is not None and getattr(
        through_model, "_history_use_through_model_id", False
    ):
        fk_field = f"{obj._meta.model_name}_id"
        return list(
            through_model.objects.filter(**{fk_field: obj.pk})
            .order_by("pk")
            .values_list("pk", flat=True)
            .distinct()
        )

    pk_field = m2m_manager.model._meta.pk.attname
    return list(
        m2m_manager.order_by(pk_field).values_list(pk_field, flat=True).distinct()
    )


def save_history_fields(obj, history_obj):
    """Sync all history_* ArrayFields on obj (and history_obj if provided)."""

    # History array fields are defined on the model as a dict with the field name as
    # key and the model of the M2M field as value

    history_array_fields = obj._history_array_fields.copy()
    m2m_save_ignore_fields = getattr(obj, "_m2m_save_ignore_fields", [])
    if m2m_save_ignore_fields:
        history_array_fields = {
            k: v
            for k, v in history_array_fields.items()
            if k not in m2m_save_ignore_fields
        }

    for m2m_history_field_name, m2m_model in history_array_fields.items():
        m2m_manager = _resolve_m2m_manager(obj, m2m_history_field_name, m2m_model)
        if m2m_manager is None:
            continue

        list_of_ids = _get_related_ids(obj, m2m_manager)
        setattr(obj, m2m_history_field_name, list_of_ids)

    obj.save_without_historical_record()

    # Now set the same list of IDs on the history object
    if history_obj:
        for m2m_history_field_name in obj._history_array_fields:
            setattr(
                history_obj,
                m2m_history_field_name,
                getattr(obj, m2m_history_field_name),
            )

        history_obj.save()


def save_history_field(obj, history_obj, history_field_name):
    """Sync a single history_* ArrayField on obj (and history_obj if provided)."""

    history_array_fields = getattr(obj, "_history_array_fields", {})
    if history_field_name not in history_array_fields:
        return

    ignore_fields = set(getattr(obj, "_m2m_save_ignore_fields", []))
    if history_field_name in ignore_fields:
        return

    model_ref = history_array_fields[history_field_name]
    m2m_manager = _resolve_m2m_manager(obj, history_field_name, model_ref)
    if m2m_manager is None:
        return

    ids = _get_related_ids(obj, m2m_manager)
    setattr(obj, history_field_name, ids)
    obj.save_without_historical_record(update_fields=[history_field_name])

    if history_obj is not None:
        setattr(history_obj, history_field_name, ids)
        history_obj.save(update_fields=[history_field_name])
