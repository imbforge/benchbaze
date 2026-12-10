import logging
import os
import uuid

from django.contrib import admin, messages
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.shortcuts import render
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html

from collection.shared.admin import (
    AddLocationInline,
    BiologicalAgentRegisterEntryInline,
    CollectionUserProtectionAdmin,
    CustomGuardedModelAdmin,
    GmoRegisterEntryInline,
    LocationInline,
    SortAutocompleteResultsId,
)
from collection.shared.forms import PersistentClearableFileInput
from collection.shared.map_dna.utils.common import get_map_dna_feature_names
from collection.shared.map_dna.utils.detect_features import detect_map_dna_features
from common.admin import AddDocFileInlineMixin, DocFileInlineMixin, save_history_field
from compliance.gmo_register.models import GenTechMethod
from compliance.models import SequenceFeature

from .models import PlasmidDoc
from .search import PlasmidQLSchema

logger = logging.getLogger("logfile")


class PlasmidDocInline(DocFileInlineMixin):
    """Inline to view existing plasmid documents"""

    model = PlasmidDoc


class PlasmidAddDocInline(AddDocFileInlineMixin):
    """Inline to add new plasmid documents"""

    model = PlasmidDoc


class GmoRegisterEntryInlinePlasmid(GmoRegisterEntryInline):
    """Inline to view the GMO Register Entry for a plasmid"""

    def get_formset(self, request, obj=None, **kwargs):
        """Conditionally collapse the inline if there are no viruses in the cell line with safety level > 1"""

        formset = super().get_formset(request, obj, **kwargs)

        if "gentech_methods" in formset.form.base_fields:
            transformation = GenTechMethod.objects.get(
                english_name__iexact="transformation"
            )
            formset.form.base_fields["gentech_methods"].initial = [transformation.pk]
        if "ecoli_strains" in formset.form.base_fields:
            formset.form.base_fields[
                "ecoli_strains"
            ].initial = request.tenant.ecoli_strain_ids
        return formset


class PlasmidAdmin(
    SortAutocompleteResultsId,
    CustomGuardedModelAdmin,
    CollectionUserProtectionAdmin,
):
    def _save_model_approval(self, request, obj, new_obj):
        if new_obj:
            # If the request's user is the principal investigator, approve the record
            # right away. If not, create an approval record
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
            # Check if the disapprove button was clicked. If so, and no approval
            # record for the object exists, create one
            if "_disapprove_record" in request.POST:
                if not obj.approval.all():
                    original_last_changed_date_time = obj.last_changed_date_time
                    obj.approval.create(
                        activity_type="changed", activity_user=obj.created_by
                    )
                    obj.last_changed_approval_by_pi = False
                    obj.approval_user = None
                    obj.save_without_historical_record()
                    self.model.objects.filter(id=obj.pk).update(
                        last_changed_date_time=original_last_changed_date_time
                    )
                return "disapproved"
            # Approve right away if the request's user is the principal investigator or is
            # a project leader for one of the FormZ projects associated with the object.
            # If not, create an approval record if one does not already exist, or update
            # the existing approval record's edited field if a message was sent
            if (
                request.user.is_pi
                and request.user.id
                in obj.compliance_projects.all().values_list(
                    "project_leader__id", flat=True
                )
            ):
                obj.last_changed_approval_by_pi = True
                if not obj.created_approval_by_pi:
                    obj.created_approval_by_pi = True  # Set created_approval_by_pi to True, should it still be None or False
                obj.approval_user = request.user
                obj.approval_by_pi_date_time = timezone.now()
                if obj.approval.all().exists():
                    approval_records = obj.approval.all()
                    approval_records.delete()
            else:
                obj.last_changed_approval_by_pi = False
                obj.approval_user = None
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
                        if timezone.now() > approval_obj.message_date_time:
                            approval_obj.edited = True
                            approval_obj.save()

        return None

    def _save_model(self, request, obj, form, change):
        is_new_map = False
        self.is_new_map = False
        new_obj = False
        self.new_obj = False
        self.clear_sequence_features = False

        # New objects
        if obj.pk is None:
            obj.id = (
                self.model.objects.order_by("-id").first().id + 1
                if self.model.objects.exists()
                else 1
            )
            obj.created_by = request.user
            obj.save()
            new_obj = True
            self.new_obj = True

            # If a map is present, enable renaming and previewing after initial save
            if obj.map_dna:
                is_new_map = True
                self.is_new_map = True

            # Approval logic for new objects
            self._save_model_approval(request, obj, new_obj=True)

        # Existing objects
        else:
            # Approval logic for existing objects
            approval = self._save_model_approval(request, obj, new_obj=False)

            if approval == "disapproved":
                return

            saved_obj = self.model.objects.get(pk=obj.pk)

            # If the map has changed to...
            if obj.map_dna.name != saved_obj.map_dna.name:
                # A new map: enable renaming and previewing after save
                if obj.map_dna:
                    is_new_map = True
                    self.is_new_map = True
                    obj.save_without_historical_record()
                # No map: clear sequence features
                else:
                    self.clear_sequence_features = True
                    obj.save()
            else:
                obj.save()

        # Rename map
        if is_new_map and getattr(obj, "map_dna", None):
            storage = obj.map_dna.storage
            old_name = obj.map_dna.name
            map_ext = os.path.splitext(old_name)[1].lower()
            timestamp = timezone.now().strftime("%Y%m%d_%H%M%S_%f")
            new_name = os.path.join(
                self.model._model_upload_to + "map_dna/",
                f"{self.model._model_abbreviation}{request.tenant.lab_abbreviation_for_files}{obj.id}_{timestamp}{map_ext}",
            )
            if old_name != new_name:
                with storage.open(old_name, "rb") as f:
                    content = ContentFile(f.read())
                saved_path = storage.save(new_name, content)
                obj.map_dna.name = saved_path
                storage.delete(old_name)
            obj.save()

            # For new records
            # 1) delete first history record, which contains the unformatted map name
            # 2) change the newest history record's history_type from changed (~) to created (+)
            # This removes the duplicate history record created when automatically generating a map name
            if new_obj:
                obj.history.last().delete()
                history_obj = obj.history.first()
                history_obj.history_type = "+"
                history_obj.save()

    djangoql_schema = PlasmidQLSchema
    inlines = [
        GmoRegisterEntryInlinePlasmid,
        BiologicalAgentRegisterEntryInline,
        LocationInline,
        AddLocationInline,
        PlasmidDocInline,
        PlasmidAddDocInline,
    ]
    change_form_template = "admin/collection/plasmid/change_form.html"
    add_form_template = "admin/collection/plasmid/change_form.html"

    def save_model(self, request, obj, form, change):
        self._save_model(request, obj, form, change)
        # Clean up the temp file now that the upload has been saved successfully
        temp_rel_path = getattr(request, "_map_dna_temp_path", None)
        if temp_rel_path:
            try:
                default_storage.delete(temp_rel_path)
            except Exception:
                pass
            request._map_dna_temp_path = None

    def save_related(self, request, form, formsets, change):
        self.redirect_to_obj_page = False

        admin.ModelAdmin.save_related(self, request, form, formsets, change)

        obj = self.model.objects.get(pk=form.instance.id)

        gmo_register_entry = obj.gmo_register_entry.get()
        sequence_features_changed = False

        # If needed, clear sequence features
        if self.clear_sequence_features:
            gmo_register_entry.sequence_features.clear()
            sequence_features_changed = True

        # If needed, add map features to sequence features, and display a warning message
        # if any map features could not be added
        if self.is_new_map:
            if not self.new_obj:
                gmo_register_entry.sequence_features.clear()
                sequence_features_changed = True

            feature_ids = request.POST.get("map_dna_sequence_feature_ids")
            if feature_ids:
                sequence_features = SequenceFeature.objects.filter(
                    id__in=feature_ids.split(",")
                )
                gmo_register_entry.sequence_features.add(*list(sequence_features))
                sequence_features_changed = True

            # Fall back in case the user hasn't saved the map from OVE
            else:
                map_dna_seqrecord = obj.get_map_dna_seqrecord()
                if map_dna_seqrecord:
                    # Detect features
                    annotated_seqrecord = detect_map_dna_features(map_dna_seqrecord)
                    feature_names = get_map_dna_feature_names(annotated_seqrecord)
                    if feature_names:
                        feature_names = [
                            n.replace(" (fragment)", "") for n in feature_names
                        ]
                        sequence_features = SequenceFeature.objects.filter(
                            alias__label__in=feature_names
                        ).distinct()
                        aliases = list(
                            sequence_features.values_list("alias__label", flat=True)
                        )
                        gmo_register_entry.sequence_features.add(
                            *list(sequence_features)
                        )
                        sequence_features_changed = True
                        unknown_feat_name_list = [
                            feat for feat in feature_names if feat not in aliases
                        ]

                        if unknown_feat_name_list:
                            self.redirect_to_obj_page = True
                            unknown_feat_name_list = str(unknown_feat_name_list)[
                                1:-1
                            ].replace("'", "")
                            messages.warning(
                                request,
                                format_html(
                                    "The following map features were not added to "
                                    "<span style='background-color:rgba(0,0,0,0.1);'>Sequence Features</span>,"
                                    " because they cannot be found in the database: "
                                    "<span class='missing-compliance-sequence-features' style='background-color:rgba(255,0,0,0.2)'>{}</span>. "
                                    "You may want to add them manually yourself below.",
                                    unknown_feat_name_list,
                                ),
                            )

        # For new records without map preview, delete first history record,
        # which contains the unformatted map name, and change the newer history
        # record's history_type from changed (~) to created (+). This gets rid of
        # a duplicate history record created when automatically generating a map name
        if self.new_obj and not self.is_new_map:
            obj.save()
            obj.history.last().delete()
            history_obj = obj.history.first()
            history_obj.history_type = "+"
            history_obj.save()
        else:
            obj.save_without_historical_record()

        # If sequence features were changed, create a new history record for the GmoRegisterEntry
        # and save the sequence features to the history field
        if sequence_features_changed:
            gmo_register_entry.history_change_reason = "Updated sequence features"
            gmo_register_entry.save()
            new_entry_history = gmo_register_entry.history.order_by(
                "-history_date", "-history_id"
            ).first()
            save_history_field(
                gmo_register_entry, new_entry_history, "history_sequence_features"
            )

        super().save_history_fields(form, obj)

    def response_add(self, request, obj, post_url_continue=None):
        # If the map features could not be automatically added to sequence features because
        # they were not found in the database, redirect back to the object page
        if self.redirect_to_obj_page:
            post = request.POST.copy()
            post.update({"_continue": ""})
            request.POST = post

        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request, obj):
        if self.redirect_to_obj_page:
            post = request.POST.copy()
            post.update({"_continue": ""})
            request.POST = post

        return super().response_change(request, obj)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        self._restore_temp_file(request)
        extra_context = extra_context or {}

        obj = self.model.objects.get(pk=object_id)
        if (
            request.user == obj.created_by
            or request.user.is_elevated_user
            or obj.created_by.is_past_member
            or request.user.has_perm(
                f"{self.model._meta.app_label}.change_{self.model._meta.model_name}",
                obj,
            )
        ):
            extra_context.update({"show_redetect_save": True})

        return super().change_view(request, object_id, form_url, extra_context)

    def add_view(self, request, form_url="", extra_context=None):
        self._restore_temp_file(request)
        return super().add_view(request, form_url, extra_context)

    def _restore_temp_file(self, request):
        """Called at the top of add_view/change_view for every POST

        - If the POST includes a new map_dna upload: copy it to
          uploads/temp/ and store the temp path on request so that
          get_form can wire it into the widget's hidden input (for the
          case where validation fails and the form is re-rendered)

        - If the POST has no map_dna but carries a map_dna_temp_path:
          restore the file from disk into request.FILES so that form
          validation treats it as a fresh upload
        """

        if request.method != "POST":
            return

        if "map_dna" in request.FILES:
            # NEW UPLOAD
            # Save a copy to temp so that, if validation fails, the widget can
            # re-render the hidden input that carries the path to the next POST

            # Clean up any previous temp file for this field, in case the user tries
            # multiple times to upload a file that fails validation
            old_temp = request.POST.get("map_dna_temp_path", "")
            try:
                if old_temp and default_storage.exists(old_temp):
                    default_storage.delete(old_temp)
            except Exception as exc:
                logger.exception(
                    "_restore_temp_file: failed to delete old temp file: %s", exc
                )
                return

            # Save new file to temp and store temp path on request for get_form
            file = request.FILES["map_dna"]
            temp_rel_path = f"temp/map_dna_temp_{uuid.uuid4().hex}{os.path.splitext(file.name)[1].lower() if file.name else ''}"
            try:
                file.seek(0)
                default_storage.save(temp_rel_path, ContentFile(file.read()))
                file.seek(0)
                request._map_dna_temp_path = temp_rel_path
                request._map_dna_original_filename = file.name
            except Exception as exc:
                logger.exception(
                    "_restore_temp_file: failed to save upload to temp: %s", exc
                )
            return

        # RESTORE FROM TEMP
        temp_rel_path = request.POST.get("map_dna_temp_path", "")
        if not temp_rel_path:
            return

        # Path must stay inside uploads/temp/
        try:
            if not (default_storage.exists(temp_rel_path)):
                return
        except Exception as exc:
            logger.exception(
                "_restore_temp_file: failed to check existence of temp file: %s", exc
            )
            return

        with default_storage.open(temp_rel_path, "rb") as fh:
            content = fh.read()

        # Keep the temp file on disk — it stays valid for subsequent re-renders
        # until the form finally saves (cleanup happens in save_model)
        request._map_dna_temp_path = temp_rel_path

        request._map_dna_original_filename = os.path.basename(temp_rel_path)
        request.FILES = request.FILES.copy()
        request.FILES["map_dna"] = SimpleUploadedFile(
            os.path.basename(temp_rel_path), content
        )

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "map_dna":
            kwargs["widget"] = PersistentClearableFileInput
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        # Wire the temp path into the widget so that, if the form is re-rendered due
        # to validation errors, the user doesn't lose their uploaded file
        # and have to re-upload it
        temp_path = getattr(request, "_map_dna_temp_path", None)
        orig_name = getattr(request, "_map_dna_original_filename", None)
        if "map_dna" in form.base_fields:
            widget = PersistentClearableFileInput(
                temp_path=temp_path,
                original_filename=orig_name,
            )
            widget.is_required = form.base_fields["map_dna"].required
            form.base_fields["map_dna"].widget = widget

        # For new objects
        if not obj:
            # Set default E. coli strains
            # if "compliance_ecoli_strains" in form.base_fields:
            #     form.base_fields[
            #         "compliance_ecoli_strains"
            #     ].initial = request.tenant.ecoli_strain_ids
            # Set storage type
            if (
                "storage_type" in form.base_fields
                and request.tenant.plasmid_storage_type
            ):
                form.base_fields[
                    "storage_type"
                ].initial = request.tenant.plasmid_storage_type
        return form

    def get_urls(self):
        return [
            path(
                "<path:object_id>/map_dna_static_preview/",
                self.admin_site.admin_view(self.map_dna_static_preview),
                name=f"map_dna_static_preview_{self.model._meta.model_name}",
            ),
        ] + super().get_urls()

    def map_dna_static_preview(self, request, *args, **kwargs):
        # Render with admin context for styling

        obj = self.model.objects.get(pk=kwargs["object_id"])

        return render(
            request,
            "admin/collection/shared/map_dna_svg_preview.html",
            context={"object": obj},
        )
