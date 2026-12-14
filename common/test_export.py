"""
Tests for common/export.py and common/actions.py

Test coverage for:
- Export actions (XLSX, TSV)
- Export resource creation
- Custom export fields (created_by, locations)
- Export queryset optimization
"""

from django_tenants.test.cases import FastTenantTestCase

from collection.antibody.models import Antibody
from common.actions import (
    _dehydrate_created_by,
    create_export_resource,
    export_action,
    optimize_export_queryset,
)
from common.export import export_objects_file
from common.models import User


class ExportResourceTests(FastTenantTestCase):
    """Test export resource creation"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="exporter@example.com",
            username="exporter",
            password="pass",
            first_name="Export",
            last_name="User",
        )

    def test_create_export_resource_basic(self):
        """Should create export resource with specified fields"""
        export_resource_class = create_export_resource(
            Antibody, export_field_names=["id", "name"]
        )

        self.assertIsNotNone(export_resource_class)
        resource_instance = export_resource_class()
        self.assertEqual(resource_instance._meta.model, Antibody)

    def test_create_export_resource_uses_model_export_fields(self):
        """Should use _export_field_names from model by default"""
        export_resource_class = create_export_resource(Antibody)

        resource_instance = export_resource_class()
        # Should include fields defined in Antibody._export_field_names
        self.assertIsNotNone(resource_instance._meta.fields)

    def test_create_export_resource_with_created_by(self):
        """Should add custom dehydrate method for created_by field"""
        antibody = Antibody.objects.create(
            name="Test AB", species_isotype="Mouse IgG", created_by=self.user
        )

        # Mock model admin to use as source
        class MockSource:
            model = Antibody

        export_resource_class = create_export_resource(
            MockSource(), export_field_names=["id", "name", "created_by"]
        )

        resource_instance = export_resource_class()
        # Test dehydrate method is set
        self.assertTrue(hasattr(resource_instance, "dehydrate_created_by"))


class DehydrateMethodsTests(FastTenantTestCase):
    """Test custom dehydrate methods"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass",
            first_name="John",
            last_name="Doe",
        )

    def test_dehydrate_created_by_with_full_name(self):
        """Should format created_by with full name and email"""

        class MockObj:
            created_by = None

        obj = MockObj()
        obj.created_by = self.user

        result = _dehydrate_created_by(obj)

        self.assertIn("John Doe", result)
        self.assertIn("test@example.com", result)  # USERNAME_FIELD is email
        self.assertEqual(result, "John Doe, test@example.com")

    def test_dehydrate_created_by_without_full_name(self):
        """Should fall back to email when no full name"""
        user_no_name = User.objects.create_user(
            email="noname@example.com", username="noname", password="pass"
        )

        class MockObj:
            created_by = None

        obj = MockObj()
        obj.created_by = user_no_name

        result = _dehydrate_created_by(obj)

        self.assertEqual(result, "noname@example.com")  # Should be email

    def test_dehydrate_created_by_no_user(self):
        """Should return empty string when no created_by"""

        class MockObj:
            created_by = None

        obj = MockObj()

        result = _dehydrate_created_by(obj)

        self.assertEqual(result, "")


class OptimizeExportQuerysetTests(FastTenantTestCase):
    """Test queryset optimization for export"""

    def setUp(self):
        super().setUp()

    def test_optimize_export_queryset_with_locations(self):
        """Should prefetch locations when in export fields"""
        queryset = Antibody.objects.all()

        optimized = optimize_export_queryset(
            Antibody, queryset, export_field_names=["id", "name", "locations"]
        )

        # Check that prefetch_related was applied
        # This is indicated by _prefetch_related_lookups
        self.assertIn("locations__location", optimized._prefetch_related_lookups)

    def test_optimize_export_queryset_without_locations(self):
        """Should not prefetch when locations not in export fields"""
        queryset = Antibody.objects.all()

        optimized = optimize_export_queryset(
            Antibody, queryset, export_field_names=["id", "name"]
        )

        # Should not have prefetch for locations
        if hasattr(optimized, "_prefetch_related_lookups"):
            self.assertNotIn("locations__location", optimized._prefetch_related_lookups)


class ExportActionTests(FastTenantTestCase):
    """Test export action functionality"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="testexport@example.com", username="testexport", password="pass"
        )
        self.antibody1 = Antibody.objects.create(
            name="AB1", species_isotype="Mouse IgG", created_by=self.user
        )
        self.antibody2 = Antibody.objects.create(
            name="AB2", species_isotype="Rabbit IgG", created_by=self.user
        )

    def test_export_action_xlsx(self):
        """Should export queryset to XLSX format"""
        queryset = Antibody.objects.all()

        response = export_action(
            Antibody, queryset, "xlsx", export_field_names=["id", "name"]
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(".xlsx", response["Content-Disposition"])

    def test_export_action_tsv(self):
        """Should export queryset to TSV format"""
        queryset = Antibody.objects.all()

        response = export_action(
            Antibody, queryset, "tsv", export_field_names=["id", "name"]
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/tab-separated-values")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(".tsv", response["Content-Disposition"])

    def test_export_filename_includes_timestamp(self):
        """Export filename should include timestamp"""
        queryset = Antibody.objects.all()

        response = export_action(
            Antibody, queryset, "xlsx", export_field_names=["id", "name"]
        )

        content_disposition = response["Content-Disposition"]
        self.assertIn("Antibody_", content_disposition)
        # Should have date/time pattern like 20260831_
        self.assertRegex(content_disposition, r"\d{8}_\d{6}")


class ExportObjectsFileTests(FastTenantTestCase):
    """Test export file generation functions"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="testfile@example.com", username="testfile", password="pass"
        )
        self.antibody = Antibody.objects.create(
            name="Test AB", species_isotype="Mouse IgG", created_by=self.user
        )
        self.queryset = Antibody.objects.filter(id=self.antibody.id)

    def test_export_objects_file_unsupported_format(self):
        """Should raise ValueError for unsupported format"""

        # Create mock export data
        class MockExportData:
            xlsx = b"mock xlsx data"
            tsv = b"mock tsv data"

        export_data = MockExportData()

        with self.assertRaises(ValueError) as cm:
            export_objects_file(self.queryset, export_data, "pdf")

        self.assertIn("Unsupported", str(cm.exception))
        self.assertIn("pdf", str(cm.exception))


class ExportHeadersTests(FastTenantTestCase):
    """Test export headers use verbose names"""

    def setUp(self):
        super().setUp()

    def test_export_headers_use_verbose_names(self):
        """Export headers should use field verbose_name"""
        export_resource_class = create_export_resource(
            Antibody, export_field_names=["id", "name", "antibody_id"]
        )

        resource_instance = export_resource_class()
        headers = resource_instance.get_export_headers()

        # Should use verbose names, not field names
        # "id" -> "ID", "name" -> "Name", etc.
        self.assertIsInstance(headers, list)
        self.assertGreater(len(headers), 0)
        # First character should be uppercase (capitalized)
        for header in headers:
            if header:  # Skip empty headers
                self.assertTrue(header[0].isupper() or not header[0].isalpha())
