"""
Tests for form classes across the project

Test coverage for:
- common/forms.py: AtLeastOneRequiredInlineFormSet
- collection/shared/forms.py: PersistentClearableFileInput, LocationCheckNumberInlineFormSet
- collection/virus/forms.py: VirusBaseForm, VirusInsectForm, VirusMammalianForm
"""

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.forms import generic_inlineformset_factory
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.test import TestCase
from django_tenants.test.cases import FastTenantTestCase

from collection.cellline.models import CellLine
from collection.ecolistrain.models import EColiStrain
from collection.plasmid.models import Plasmid
from collection.shared.forms import (
    LocationCheckNumberInlineFormSet,
    PersistentClearableFileInput,
)
from collection.storage.models import Location, LocationItem, LocationName, Storage
from collection.virus.forms import VirusBaseForm, VirusInsectForm, VirusMammalianForm
from collection.virus.models import VirusInsect, VirusMammalian
from common.forms import AtLeastOneRequiredInlineFormSet
from compliance.models import Project as FormZProject
from compliance.models import Species

User = get_user_model()


def _make_plasmid(user, name="Helper Plasmid", **kwargs):
    defaults = {
        "name": name,
        "selection": "AmpR",
        "storage_type": "bacteria",
        "created_by": user,
    }
    defaults.update(kwargs)
    return Plasmid.objects.create(**defaults)


class AtLeastOneRequiredInlineFormSetTests(TestCase):
    """Test AtLeastOneRequiredInlineFormSet.clean() validation logic"""

    @staticmethod
    def _build_formset(cleaned_data, errors=None, model=Location):
        """Build a formset instance with clean()'s required state, bypassing
        real form/queryset wiring which is irrelevant to this method. Both
        `cleaned_data` and `errors` are read-only computed properties on
        BaseFormSet, so they're shadowed with settable ones here, and
        validate_unique() (called by BaseModelFormSet.clean()) is stubbed out
        since it also needs real bound forms."""

        class TestFormSet(AtLeastOneRequiredInlineFormSet):
            def validate_unique(self):
                pass

            @property
            def cleaned_data(self):
                return self._cleaned_data

            @cleaned_data.setter
            def cleaned_data(self, value):
                self._cleaned_data = value

            @property
            def errors(self):
                return self._errors

            @errors.setter
            def errors(self, value):
                self._errors = value

        formset = TestFormSet.__new__(TestFormSet)
        formset.model = model
        formset.cleaned_data = cleaned_data
        formset.errors = errors if errors is not None else []
        return formset

    def test_formset_clean_method_requires_one(self):
        """Should raise error when no items provided"""
        formset = self._build_formset(cleaned_data=[])

        with self.assertRaises(ValidationError) as cm:
            formset.clean()

        self.assertIn("at least one", str(cm.exception).lower())

    def test_formset_error_message_includes_model_name(self):
        """Error message should include the model's verbose name"""
        formset = self._build_formset(cleaned_data=[])

        with self.assertRaises(ValidationError) as cm:
            formset.clean()

        self.assertIn(Location._meta.verbose_name, str(cm.exception))

    def test_formset_ignores_empty_extra_forms(self):
        """Blank extra forms (no 'id' key) should not count as valid items"""
        formset = self._build_formset(cleaned_data=[{}])

        with self.assertRaises(ValidationError):
            formset.clean()

    def test_formset_passes_with_at_least_one_non_deleted_item(self):
        """Should not raise when a non-deleted item with an id exists"""
        formset = self._build_formset(cleaned_data=[{"id": 1, "DELETE": False}])

        try:
            formset.clean()
        except ValidationError:
            self.fail("Should not raise ValidationError when a valid item exists")

    def test_formset_accepts_items_marked_for_deletion(self):
        """Should allow forms marked for deletion but require at least one kept"""
        formset_fail = self._build_formset(cleaned_data=[{"id": 1, "DELETE": True}])
        with self.assertRaises(ValidationError):
            formset_fail.clean()

        formset_pass = self._build_formset(
            cleaned_data=[
                {"id": 1, "DELETE": True},
                {"id": 2, "DELETE": False},
            ]
        )
        try:
            formset_pass.clean()
        except ValidationError:
            self.fail("Should not raise ValidationError when valid item exists")

    def test_formset_skips_validation_when_form_errors_exist(self):
        """Should return early without raising if any form already has errors"""
        formset = self._build_formset(cleaned_data=[], errors=[{"field": ["bad"]}])

        # Should not raise despite having zero valid items, since per-form
        # errors already exist and take precedence
        formset.clean()


class PersistentClearableFileInputTests(TestCase):
    """Test PersistentClearableFileInput widget"""

    def test_widget_without_temp_path(self):
        """Should render normally without temp_path"""
        widget = PersistentClearableFileInput()
        html = widget.render("file_field", None)

        self.assertIsInstance(html, str)
        self.assertNotIn("_temp_path", html)

    def test_widget_with_temp_path(self):
        """Should include hidden temp_path field when provided"""
        widget = PersistentClearableFileInput(
            temp_path="/uploads/temp/file.pdf", original_filename="document.pdf"
        )
        html = widget.render("file_field", None)

        self.assertIn('name="file_field_temp_path"', html)
        self.assertIn('value="/uploads/temp/file.pdf"', html)
        self.assertIn("hidden", html)

    def test_widget_temp_path_attribute(self):
        """Should store temp_path attribute"""
        widget = PersistentClearableFileInput(temp_path="/temp/file.pdf")
        self.assertEqual(widget.temp_path, "/temp/file.pdf")

    def test_widget_original_filename_attribute(self):
        """Should store original_filename attribute"""
        widget = PersistentClearableFileInput(original_filename="myfile.pdf")
        self.assertEqual(widget.original_filename, "myfile.pdf")

    def test_widget_without_optional_params(self):
        """Should work without temp_path and original_filename"""
        widget = PersistentClearableFileInput()
        self.assertIsNone(widget.temp_path)
        self.assertIsNone(widget.original_filename)

    def test_widget_inherits_admin_file_widget(self):
        """Should be subclass of AdminFileWidget"""
        widget = PersistentClearableFileInput()
        from django.contrib.admin.widgets import AdminFileWidget

        self.assertIsInstance(widget, AdminFileWidget)


class LocationCheckNumberInlineFormSetTests(FastTenantTestCase):
    """Test LocationCheckNumberInlineFormSet validation against a real
    generic inline formset bound to a model with mandatory locations"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="locformset@example.com", username="locformset", password="pass"
        )
        self.plasmid = _make_plasmid(self.user, name="Formset Plasmid")

        ct = ContentType.objects.get_for_model(Plasmid)
        self.storage = Storage.objects.create(collection=ct, mandatory_location=True)
        location_name = LocationName.objects.create(name="Freezer A")
        self.location = Location.objects.create(
            storage=self.storage,
            level=1,
            name=location_name,
            storage_temperature="-80",
            storage_format="9\u00d79",
            coordinate_format="alphanumeric",
        )

        self.FormSet = generic_inlineformset_factory(
            LocationItem,
            formset=LocationCheckNumberInlineFormSet,
            fields=["location", "box", "coordinate", "comment"],
            ct_field="content_type",
            fk_field="object_id",
            extra=1,
            can_delete=True,
        )
        self.prefix = self.FormSet.get_default_prefix()

    def _data(self, location_id="", delete=False):
        data = {
            f"{self.prefix}-TOTAL_FORMS": "1",
            f"{self.prefix}-INITIAL_FORMS": "0",
            f"{self.prefix}-MIN_NUM_FORMS": "0",
            f"{self.prefix}-MAX_NUM_FORMS": "1000",
            f"{self.prefix}-0-id": "",
            f"{self.prefix}-0-location": str(location_id),
            f"{self.prefix}-0-box": "",
            f"{self.prefix}-0-coordinate": "",
            f"{self.prefix}-0-comment": "",
        }
        if delete:
            data[f"{self.prefix}-0-DELETE"] = "on"
        return data

    def test_raises_when_mandatory_and_no_location_provided(self):
        """Should be invalid when storage requires a location and none is set"""
        formset = self.FormSet(data=self._data(location_id=""), instance=self.plasmid)
        self.assertFalse(formset.is_valid())
        self.assertIn("at least one", str(formset.non_form_errors()).lower())

    def test_valid_when_mandatory_and_location_provided(self):
        """Should be valid when a location is provided"""
        formset = self.FormSet(
            data=self._data(location_id=self.location.id), instance=self.plasmid
        )
        self.assertTrue(formset.is_valid(), formset.errors)

    def test_deleted_location_not_counted(self):
        """A location marked for deletion should not satisfy the requirement"""
        formset = self.FormSet(
            data=self._data(location_id=self.location.id, delete=True),
            instance=self.plasmid,
        )
        self.assertFalse(formset.is_valid())
        self.assertIn("at least one", str(formset.non_form_errors()).lower())

    def test_not_required_when_storage_not_mandatory(self):
        """Should be valid without a location when storage doesn't mandate one"""
        self.storage.mandatory_location = False
        self.storage.save()

        formset = self.FormSet(data=self._data(location_id=""), instance=self.plasmid)
        self.assertTrue(formset.is_valid(), formset.errors)


class VirusBaseFormTests(FastTenantTestCase):
    """Test VirusBaseForm custom validation (VirusInsectForm/VirusMammalianForm
    use fields = '__all__', so valid data must satisfy every required field
    across all mixins, not just the ones under test)"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="virusformtest@example.com", username="virusformtest", password="pass"
        )
        self.project = FormZProject.objects.create(
            title="Test project",
            short_title="TP",
            short_title_english="TP EN",
            safety_level=1,
        )
        self.project.project_leader.add(self.user)
        self.plasmid = _make_plasmid(self.user)
        self.cellline = CellLine.objects.create(
            name="Helper Cell Line",
            box_name="Box A",
            parental_line_old="Unknown",
            created_by=self.user,
        )
        self.ecolistrain = EColiStrain.objects.create(
            name="Helper E. coli",
            supplier="NEB",
            us_e="Cloning",
            created_by=self.user,
        )

    def _valid_data(self, typ_e, **overrides):
        data = {
            "name": "Test Virus",
            "typ_e": typ_e,
            "type_other": "" if typ_e != "other" else "Some other type",
            "gmo_register_risk_group ": "1",
            "created_by": str(self.user.id),
            "approval_user": str(self.user.id),
            "approval_by_pi_date_time": "2024-01-01 00:00:00",
            "compliance_projects": [str(self.project.id)],
            "helper_plasmids": "",
        }
        # helper_cellline/helper_ecolistrain are only required when typ_e is
        # not 'other' (collection/virus/models.py clean_field_* methods)
        if typ_e != "other":
            data["helper_cellline"] = str(self.cellline.id)
            data["helper_ecolistrain"] = str(self.ecolistrain.id)
        data.update(overrides)
        return data

    def test_form_requires_helper_plasmids_when_type_not_other(self):
        """Should require helper_plasmids when typ_e is not 'other'"""
        form = VirusInsectForm(data=self._valid_data("baculo"))

        self.assertFalse(form.is_valid())
        self.assertIn("helper_plasmids", form.errors)
        self.assertIn("must be set", str(form.errors["helper_plasmids"]).lower())

    def test_form_allows_missing_helper_plasmids_when_type_other(self):
        """Should allow empty helper_plasmids when typ_e is 'other'"""
        form = VirusInsectForm(data=self._valid_data("other"))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertNotIn("helper_plasmids", form.errors)

    def test_form_accepts_helper_plasmids_when_type_not_other(self):
        """Should accept valid data with helper_plasmids provided"""
        form = VirusInsectForm(
            data=self._valid_data("baculo", helper_plasmids=[str(self.plasmid.id)])
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertNotIn("helper_plasmids", form.errors)


class VirusInsectFormTests(FastTenantTestCase):
    """Test VirusInsectForm"""

    def setUp(self):
        super().setUp()
        self.species = Species.objects.create(
            latin_name="Insectus testus",
            risk_group=1,
        )

    def test_form_inherits_virus_base_form(self):
        """Should inherit from VirusBaseForm"""
        self.assertTrue(issubclass(VirusInsectForm, VirusBaseForm))

    def test_form_model_is_virus_insect(self):
        """Meta.model should be VirusInsect"""
        self.assertEqual(VirusInsectForm._meta.model, VirusInsect)

    def test_form_includes_all_fields(self):
        """Meta.fields should be '__all__'"""
        self.assertEqual(VirusInsectForm.Meta.fields, "__all__")


class VirusMammalianFormTests(FastTenantTestCase):
    """Test VirusMammalianForm"""

    def setUp(self):
        super().setUp()
        self.species = Species.objects.create(
            latin_name="Mammalia testus",
            risk_group=1,
        )

    def test_form_inherits_virus_base_form(self):
        """Should inherit from VirusBaseForm"""
        self.assertTrue(issubclass(VirusMammalianForm, VirusBaseForm))

    def test_form_model_is_virus_mammalian(self):
        """Meta.model should be VirusMammalian"""
        self.assertEqual(VirusMammalianForm._meta.model, VirusMammalian)

    def test_form_includes_all_fields(self):
        """Meta.fields should be '__all__'"""
        self.assertEqual(VirusMammalianForm.Meta.fields, "__all__")

    def test_both_virus_forms_share_validation(self):
        """Both VirusInsect and VirusMammalian should use same validation logic"""
        # Both should inherit clean() from VirusBaseForm
        self.assertTrue(hasattr(VirusInsectForm, "clean"))
        self.assertTrue(hasattr(VirusMammalianForm, "clean"))

        # And both should have the same clean method from the base
        # (not overridden in subclasses)
        insect_clean = VirusInsectForm.clean
        mammalian_clean = VirusMammalianForm.clean
        # Both should reference the VirusBaseForm.clean
        self.assertEqual(insect_clean, mammalian_clean)
