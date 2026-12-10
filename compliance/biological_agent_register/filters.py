from django.contrib import admin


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
