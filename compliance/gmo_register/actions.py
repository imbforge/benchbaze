import zipfile

from bs4 import BeautifulSoup
from django.contrib import admin
from django.http import HttpResponse
from django.template.loader import get_template
from django.utils import timezone
from django.utils.text import get_valid_filename

from .utils import build_formz_context


@admin.action(description="Formblatt Z to HTML")
def formz_as_html(modeladmin, request, queryset):
    """Export ForblattZ as html"""
    from .models import Header

    compliance_header = Header.objects.first()

    # Create response
    lab_name = getattr(request.tenant, "lab_name", "")
    zip_filename = get_valid_filename(
        f"FormblattZ_{lab_name + '_' if lab_name else ''}{timezone.now().strftime('%Y-%m-%d_%H-%M-%S')}.zip"
    )
    response = HttpResponse(content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{zip_filename}"'

    # Generate zip file
    template = get_template("admin/compliance/gmoregisterentry/formz_for_export.html")
    with zipfile.ZipFile(response, "w", zipfile.ZIP_DEFLATED) as zip_file:
        # Loop through queryset and generate html for each entry
        for gmo_register_entry in queryset:
            content_object = gmo_register_entry.content_object

            html = template.render(
                build_formz_context(gmo_register_entry, compliance_header)
            )
            html = BeautifulSoup(html, features="lxml").prettify("utf-8")
            zip_file.writestr(
                f"{content_object.name_for_compliance_file} {lab_name} FormblattZ.html",
                html,
            )

    return response
