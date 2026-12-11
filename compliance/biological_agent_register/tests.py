from unittest.mock import Mock, PropertyMock, patch

from django.contrib.admin.sites import AdminSite
from django.test import TestCase
from django.utils.safestring import SafeString

from compliance.admin import BiologicalAgentRegisterEntryAdmin
from compliance.biological_agent_register.filters import (
    BiologicalAgentCreatedDateFilter,
    InfectiousStatusFilter,
)
from compliance.models import BiologicalAgentRegisterEntry


class BiologicalAgentRegisterEntryAdminTests(TestCase):
    def setUp(self):
        self.model_admin = BiologicalAgentRegisterEntryAdmin(
            BiologicalAgentRegisterEntry, AdminSite()
        )

    def test_infectious_filter_excludes_default_choice(self):
        infectious_filter = InfectiousStatusFilter(
            request=None,
            params={},
            model=BiologicalAgentRegisterEntry,
            model_admin=self.model_admin,
        )

        lookups = infectious_filter.lookups(None, self.model_admin)

        self.assertEqual(
            lookups,
            (("+", "Positive"), ("-", "Negative"), ("?", "Unknown")),
        )

    def test_infectious_filter_uses_selected_status(self):
        infectious_filter = InfectiousStatusFilter(
            request=None,
            params={"infectious": "+"},
            model=BiologicalAgentRegisterEntry,
            model_admin=self.model_admin,
        )
        queryset = Mock()

        infectious_filter.queryset(None, queryset)

        queryset.filter.assert_called_once_with(infectious="+")

    def test_created_date_filter_is_not_applied_without_selection(self):
        created_filter = BiologicalAgentCreatedDateFilter(
            request=None,
            params={},
            model=BiologicalAgentRegisterEntry,
            model_admin=self.model_admin,
        )
        queryset = Mock()

        created_filter.queryset(None, queryset)

        queryset.filter.assert_not_called()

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


class BiologicalAgentRegisterEntryFormattedContentTests(TestCase):
    def setUp(self):
        self.entry = BiologicalAgentRegisterEntry()
        self.content_object = Mock()

    def test_formatted_text_accepts_compliance_property(self):
        self.content_object.name_for_compliance_text = "Formatted text"

        with patch.object(
            BiologicalAgentRegisterEntry,
            "content_object",
            new_callable=PropertyMock,
            return_value=self.content_object,
        ):
            self.assertEqual(
                self.entry.content_object_formatted_text(),
                "Formatted text",
            )

    def test_formatted_link_accepts_compliance_property(self):
        link = SafeString('<a href="/object/">Object</a>')
        self.content_object.name_for_compliance_link = link

        with patch.object(
            BiologicalAgentRegisterEntry,
            "content_object",
            new_callable=PropertyMock,
            return_value=self.content_object,
        ):
            self.assertEqual(
                self.entry.content_object_formatted_link(),
                link,
            )

    def test_formatted_content_with_no_object_is_empty(self):
        self.assertEqual(self.entry.content_object_formatted_text(), "")
        self.assertEqual(self.entry.content_object_formatted_link(), "")
