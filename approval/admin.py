from django.contrib import admin
from django.db.models import Prefetch
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.text import capfirst

from common.filters import ContentTypeFilter
from compliance.models import GmoRegisterEntry, Project
from purchasing.models import Order

from .actions import approve_all_new_orders, approve_records, notify_user_edits_required
from .search import (
    ActivityTypeFilter,
    ActivityUserFilter,
    MessageExistsFilter,
    MessageSentFilter,
)
from collection.shared.utilities import get_gmo_register_entry


class ApprovalAdmin(admin.ModelAdmin):
    list_display = (
        "magnificent_id",
        "titled_content_type",
        "record_link",
        "coloured_activity_type",
        "activity_user",
        "history_link",
        "message_exists",
        "message_sent",
        "edited",
    )
    list_display_links = None
    list_per_page = 50
    ordering = ["content_type", "-activity_type", "object_id"]
    actions = [approve_records, notify_user_edits_required, approve_all_new_orders]
    list_filter = (
        ContentTypeFilter,
        ActivityTypeFilter,
        ActivityUserFilter,
        MessageExistsFilter,
        MessageSentFilter,
        "edited",
    )

    def get_readonly_fields(self, request, obj=None):
        # Specifies which fields should be shown as read-only and when
        if obj:
            return [
                "content_type",
                "object_id",
                "content_object",
                "activity_type",
                "activity_user",
                "message_date_time",
                "edited",
                "created_date_time",
            ]
        else:
            return [
                "created_date_time",
            ]

    def changelist_view(self, request, extra_context=None):
        # Set queryset of action approve_all_new_orders
        if (
            "action" in request.POST
            and request.POST["action"] == "approve_all_new_orders"
        ):
            if not request.POST.getlist(admin.helpers.ACTION_CHECKBOX_NAME):
                post = request.POST.copy()
                for u in Order.objects.all():
                    post.update({admin.helpers.ACTION_CHECKBOX_NAME: str(u.id)})
                request._set_post(post)
        return super().changelist_view(request, extra_context=extra_context)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        # Optimize queries for content_object, content_type, and activity_user to reduce database hits
        qs = qs.select_related("content_type", "activity_user").prefetch_related(
            "content_object"
        )

        # If user is an Approval manager but not an elevated user
        # show only collection items, not orders

        if request.user.is_elevated_user:
            return qs
        elif request.user.is_approval_manager:
            # Only collection items, not orders, and exclude oligos
            qs = qs.filter(content_type__app_label="collection").exclude(
                content_type__model="oligo"
            )
            # Cache only projects led by the request user on each GMO register entry.
            qs = qs.prefetch_related(
                Prefetch(
                    "content_object__gmo_register_entry",
                    queryset=GmoRegisterEntry.objects.prefetch_related(
                        Prefetch(
                            "projects",
                            queryset=Project.objects.filter(
                                project_leader=request.user
                            ).distinct(),
                            to_attr="user_led_projects",
                        )
                    ),
                )
            )
            # Filter the queryset to include only approval records associated with GMO register entries
            # that have projects led by the request user.
            approval_record_ids = [
                approval_record.id
                for approval_record in qs
                if (entry := get_gmo_register_entry(approval_record.content_object))
                and entry.user_led_projects
            ]
            return qs.filter(id__in=approval_record_ids)
        else:
            return qs

    @admin.display(description="Record")
    def record_link(self, instance):
        """Custom link to a record field for changelist_view"""

        url = reverse(
            f"admin:{instance.content_object._meta.app_label}_"
            f"{instance.content_object._meta.model_name}_change",
            args=(instance.content_object.id,),
        )
        record_name = str(instance.content_object)
        record_name = record_name[:50] + "..." if len(record_name) > 50 else record_name

        return mark_safe(
            f'<a class="magnific-popup-iframe-original-object" href="{url}" '
            f'target="_blank" rel="noopener noreferrer">{record_name}</a>'
        )

    @admin.display(description="History")
    def history_link(self, instance):
        """Custom link to a record's history field for changelist_view"""

        url = reverse(
            f"admin:{instance.content_object._meta.app_label}_"
            f"{instance.content_object._meta.model_name}_history",
            args=(instance.content_object.id,),
        )

        return mark_safe(
            f'<a class="magnific-popup-iframe-history" href="{url}" '
            'target="_blank" rel="noopener noreferrer">History</a>'
        )

    @admin.display(description="Type", ordering="content_type")
    def titled_content_type(self, instance):
        """Custom link to a record's history field for changelist_view"""

        return capfirst(instance.content_type.model_class()._meta.verbose_name)

    @admin.display(description="Activity type", ordering="activity_type")
    def coloured_activity_type(self, instance):
        """Show created activity_type in red"""

        if instance.activity_type == "created":
            return mark_safe('<span class="activity-created"">Created</span>')
        elif instance.activity_type == "changed":
            return "Changed"

    @admin.display(description="Message sent?", boolean=True)
    def message_sent(self, instance):
        """Show whether a message has been sent or not"""

        if instance.message_date_time:
            return True
        else:
            return False

    @admin.display(description="Message?", boolean=True, ordering="message")
    def message_exists(self, instance):
        """Show whether a message exists"""

        return bool(instance.message)

    @admin.display(description="Approval ID")
    def magnificent_id(self, instance):
        """Show approval record link for magnificent popup"""

        url = reverse(
            f"admin:{self.model._meta.app_label}_{self.model._meta.model_name}_change",
            args=(instance.id,),
        )
        return mark_safe(
            f'<a class="magnific-popup-iframe-id" href="{url}" '
            f'target="_blank" rel="noopener noreferrer">{instance.id}</a>'
        )
