from datetime import date

from django.contrib import admin
from django.utils import timezone


class BiologicalAgentCreatedDateFilter(admin.SimpleListFilter):
    title = "created"
    parameter_name = "created_date_time"

    def lookups(self, request, model_admin):
        current_year = timezone.localdate().year
        return tuple(
            (str(year), str(year)) for year in range(current_year, current_year - 5, -1)
        )

    def queryset(self, request, queryset):
        if not self.value():
            return queryset

        try:
            year = int(self.value())
        except (TypeError, ValueError):
            return queryset

        start = date(year, 1, 1)
        next_start = date(year + 1, 1, 1)
        return queryset.filter(
            created_date_time__date__gte=start,
            created_date_time__date__lt=next_start,
        )


class InfectiousStatusFilter(admin.SimpleListFilter):
    title = "infectious"
    parameter_name = "infectious"

    def lookups(self, request, model_admin):
        # Filter out "" from the choices
        choices = model_admin.model._meta.get_field("infectious").choices
        return tuple((value, label) for value, label in choices if value)

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(infectious=self.value())
        return queryset
