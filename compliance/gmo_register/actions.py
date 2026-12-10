import zipfile

from bs4 import BeautifulSoup
from django.contrib import admin
from django.http import HttpResponse
from django.template.loader import get_template
from django.utils import timezone
from django.utils.text import get_valid_filename


@admin.action(description="Formblatt Z to HTML")
def formz_as_html(modeladmin, request, queryset):
    """Export ForblattZ as html"""
    from .models import Header

    compliance_header = Header.objects.first()

    # Create response
    lab_name = getattr(request.tenant, "lab_name", "")
    lab_name = lab_name + "_" if lab_name else ""
    zip_filename = get_valid_filename(
        f"FormblattZ_{lab_name}{timezone.now().strftime('%Y-%m-%d_%H-%M-%S')}.zip"
    )
    response = HttpResponse(content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{zip_filename}"'

    # Generate zip file
    template = get_template("admin/compliance/gmo_register/formz_for_export.html")
    with zipfile.ZipFile(response, "w", zipfile.ZIP_DEFLATED) as zip_file:
        # Loop through queryset and generate html for each entry
        for gmo_register_entry in queryset:
            content_object = gmo_register_entry.content_object
            sequence_features = content_object.gmo_register_sequence_features
            content_object.gmo_register_sequence_features_uncommon = (
                sequence_features.filter(common_feature=False)
            )
            content_object.gmo_register_sequence_features_common = (
                sequence_features.filter(common_feature=True)
            )

            html = template.render(
                {
                    "compliance_header": compliance_header,
                    "gmo_register_entry": gmo_register_entry,
                    "content_object": content_object,
                }
            )
            # Beautify the html to make it more readable
            html = BeautifulSoup(html, features="lxml")
            html = html.prettify("utf-8")

            filename = f"{get_valid_filename(content_object.name_for_compliance_text)}_{lab_name}FormblattZ.html"
            zip_file.writestr(filename, html)

    return response
