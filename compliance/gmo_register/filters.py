from datetime import date

from django.contrib import admin
from django.db.models import Q
from django.utils import timezone


class SingleValueListFilterMixin:
    def __init__(self, request, params, model, model_admin):
        params = {
            key: value if isinstance(value, (list, tuple)) else [value]
            for key, value in params.items()
        }
        super().__init__(request, params, model, model_admin)


class OrganismEffectiveCreatedDateFilter(
    SingleValueListFilterMixin, admin.SimpleListFilter
):
    title = "organism created"
    parameter_name = "effective_created_date"

    def lookups(self, request, model_admin):
        current_year = timezone.localdate().year
        return tuple(
            (str(year), str(year)) for year in range(current_year, current_year - 5, -1)
        )

    def queryset(self, request, queryset):
        # If no year is selected, return the unfiltered queryset
        if not self.value():
            return queryset

        # If a year is selected, filter the queryset to include only records created in that year
        try:
            year = int(self.value())
        except (TypeError, ValueError):
            return queryset

        # Define the start and end dates for the selected year
        start = date(year, 1, 1)
        next_start = date(year + 1, 1, 1)
        explicit = Q(
            organism_created_date__gte=start, organism_created_date__lt=next_start
        )
        fallback = Q(
            organism_created_date__isnull=True,
            created_date_time__date__gte=start,
            created_date_time__date__lt=next_start,
        )
        return queryset.filter(explicit | fallback)


class OrganismDestroyedDateFilter(SingleValueListFilterMixin, admin.SimpleListFilter):
    title = "organism destroyed"
    parameter_name = "organism_destroyed"

    def lookups(self, request, model_admin):
        return (
            ("yes", "Yes"),
            ("no", "No"),
        )

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(organism_destroyed_date__isnull=False)
        if self.value() == "no":
            return queryset.filter(organism_destroyed_date__isnull=True)
        return queryset
