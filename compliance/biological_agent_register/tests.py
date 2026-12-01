from django.contrib.admin.sites import AdminSite
from django.test import TestCase

from compliance.admin import BiologicalAgentRegisterEntryAdmin
from compliance.models import BiologicalAgentRegisterEntry


class BiologicalAgentRegisterEntryAdminTests(TestCase):
    def setUp(self):
        self.model_admin = BiologicalAgentRegisterEntryAdmin(
            BiologicalAgentRegisterEntry, AdminSite()
        )

    def test_add_view_fields_include_generic_relation_fields(self):
        fields = self.model_admin.get_fields(request=None, obj=None)

        self.assertIn("content_type", fields)
        self.assertIn("object_id", fields)

    def test_change_view_fields_hide_generic_relation_fields(self):
        fields = self.model_admin.get_fields(
            request=None, obj=BiologicalAgentRegisterEntry()
        )

        self.assertEqual(fields[0], "content_object_formatted_link")
        self.assertNotIn("content_type", fields)
        self.assertNotIn("object_id", fields)

        readonly_fields = self.model_admin.get_readonly_fields(
            request=None, obj=BiologicalAgentRegisterEntry()
        )
        self.assertIn("infectious", readonly_fields)
        self.assertNotIn("content_type", readonly_fields)
        self.assertNotIn("object_id", readonly_fields)
