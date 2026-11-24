from django.contrib import admin
from django.contrib.contenttypes.models import ContentType
from django.utils.text import capfirst


class ContentTypeFilter(admin.SimpleListFilter):
    title = "record type"

    # Parameter for the filter that will be used in the URL query.
    parameter_name = "record_type"

    def lookups(self, request, model_admin):
        """Show only models for which records to be approved exist"""

        # Get content types for which approvals exist, and show them in order of model name
        ct_ids = (
            model_admin.model.objects.all()
            .values_list("content_type__id", "content_type__model")
            .distinct()
            .order_by("content_type__model")
            .values_list("content_type__id", flat=True)
        )
        # Get the content type names for the content type ids, and return as choices for the filter
        return tuple(
            (
                str(ct_id),
                capfirst(
                    ContentType.objects.get(id=ct_id).model_class()._meta.verbose_name
                ),
            )
            for ct_id in ct_ids
        )

    def queryset(self, request, queryset):
        """
        Returns the filtered queryset based on the value
        provided in the query string and retrievable via
        `self.value()`.
        """

        if self.value():
            return queryset.filter(content_type=int(self.value()))
        else:
            return queryset
