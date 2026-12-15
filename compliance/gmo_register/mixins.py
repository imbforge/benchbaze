from django.apps import apps
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import path, re_path
from django.utils.encoding import force_str
from django.utils.text import capfirst

from .models import GmoRegisterEntry, Header
from .update_zkbs_records import (
    update_zkbs_celllines,
    update_zkbs_oncogenes,
    update_zkbs_plasmids,
)


class ComplianceAdminSiteMixin:
    def get_compliance_urls(self):
        return [
            path(
                "compliance/gmoregisterentry/<int:object_id>/formblattz/",
                self.admin_view(self.formz_view),
                name="compliance_gmoregisterentry_formblattz",
            ),
            re_path(
                r"^compliance/(?P<model_name>.*)/upload_zkbs_excel_file$",
                self.admin_view(self.upload_zkbs_excel_file_view),
            ),
        ]

    def formz_view(self, request, *args, **kwargs):
        """View for Formblatt Z form"""
        obj = get_object_or_404(GmoRegisterEntry, pk=kwargs["object_id"])
        content_object = obj.content_object
        if content_object is None:
            raise Http404

        # Get the effective zkbs_cell_line for the gmo_register_entry and set it
        # as an attribute on the object
        obj.effective_zkbs_cell_line = obj.get_effective_zkbs_cell_line()

        # Get the sequence features for the content object, filter them into common and uncommon features,
        # and set them as attributes on the content object
        sequence_features = content_object.gmo_register_sequence_features
        content_object.gmo_register_sequence_features_uncommon = (
            sequence_features.filter(common_feature=False)
        )
        content_object.gmo_register_sequence_features_common = sequence_features.filter(
            common_feature=True
        )

        opts = GmoRegisterEntry._meta

        context = {
            **self.each_context(request),
            "title": f"Formblatt Z: {content_object.name_for_compliance_text}",
            "module_name": capfirst(opts.verbose_name_plural),
            "opts": opts,
            "app_label": opts.app_label,
            "compliance_header": Header.objects.first(),
            "gmo_register_entry": obj,
            "content_object": content_object,
        }

        return render(request, "admin/compliance/gmo_register/formz.html", context)

    def upload_zkbs_excel_file_view(self, request, *args, **kwargs):
        """View for form to upload Excel files from ZKBS and update
        database"""

        # Only allow relevant user types to access this view
        if not (request.user.is_elevated_user or request.user.is_compliance_manager):
            raise PermissionDenied

        # Set link to ZKBS pages for cell lines, oncogenes and plasmids
        allowed_models = {
            "zkbscellline": "https://zag.bvl.bund.de/zelllinien/index.jsf?dswid=5287&dsrid=51",
            "zkbsoncogene": "https://zag.bvl.bund.de/onkogene/index.jsf?dswid=5287&dsrid=864",
            "zkbsplasmid": "https://zag.bvl.bund.de/vektoren/index.jsf?dswid=5287&dsrid=234",
        }

        # Get model name
        model_name = kwargs["model_name"]

        # Check that that the page is rendered only for the models specified above
        if model_name in [m_name for m_name, url in allowed_models.items()]:
            # Set some variables for the admin view
            app_label = "formz"
            model = apps.get_model(app_label, model_name)
            opts = model._meta
            verbose_model_name_plural = capfirst(force_str(opts.verbose_name_plural))

            file_missing_error = False

            # If the form has been posted
            if request.method == "POST":
                file_processing_errors = []

                # Check that a file is present
                if "file" in request.FILES:
                    # Based on model, call relative function
                    if model_name == "zkbscellline":
                        file_processing_errors = update_zkbs_celllines(
                            request.FILES["file"].file
                        )
                    elif model_name == "zkbsoncogene":
                        file_processing_errors = update_zkbs_oncogenes(
                            request.FILES["file"].file
                        )
                    elif model_name == "zkbsplasmid":
                        file_processing_errors = update_zkbs_plasmids(
                            request.FILES["file"].file
                        )

                    # Collect errors, if any
                    if file_processing_errors:
                        for e in file_processing_errors:
                            messages.error(request, e)
                    else:
                        messages.success(
                            request,
                            f"The {verbose_model_name_plural} have been updated successfully.",
                        )

                    return HttpResponseRedirect(".")

                else:
                    file_missing_error = True

            context = {
                "title": "Update " + verbose_model_name_plural,
                "module_name": verbose_model_name_plural,
                "site_header": self.site_header,
                "has_permission": self.has_permission(request),
                "app_label": app_label,
                "opts": opts,
                "site_url": self.site_url,
                "zkbs_url": allowed_models[model_name],
                "file_missing_error": file_missing_error,
            }

            return render(request, "admin/compliance/update_zkbs_records.html", context)

        else:
            raise Http404()
