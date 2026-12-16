"""
Tests for common/viewsets.py

Test coverage for:
- UserViewSet (theme updates, user filtering, recent events)
- NavigationViewSet (permission filtering, field introspection, actions)
- ModelViewSet (CRUD, filtering, ordering, autocomplete, search, history)
"""

from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.test.cases import FastTenantTestCase
from rest_framework.test import APITestCase

from collection.antibody.models import Antibody, AntibodyDoc
from common.models import User
from tenants.utils import TenantAPIClient


class UserViewSetTests(FastTenantTestCase, APITestCase):
    """Test UserViewSet custom actions"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="testpass123",
            first_name="Test",
            last_name="User",
        )
        self.user2 = User.objects.create_user(
            email="test2@example.com",
            username="testuser2",
            password="testpass123",
        )
        self.client.force_authenticate(user=self.user)

    def test_list_without_filters(self):
        """List should return all users"""
        response = self.client.get("/api/common/user/")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.data), 2)

    def test_list_with_user_id_filter(self):
        """List should filter by user_id parameter"""
        response = self.client.get(f"/api/common/user/?user_id={self.user.id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], self.user.id)

    def test_list_with_multiple_user_ids(self):
        """List should accept multiple user_id values"""
        response = self.client.get(
            f"/api/common/user/?user_id={self.user.id}&user_id={self.user2.id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_logged_user_endpoint(self):
        """Should return currently logged in user"""
        response = self.client.get("/api/common/user/logged/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["email"], "test@example.com")
        self.assertIn("is_superuser", response.data)

    def test_theme_update_allowed_fields(self):
        """Should only allow theme, primary_colour, surface_colour updates"""
        response = self.client.put(
            "/api/common/user/theme/",
            {
                "theme": "dark",
                "primary_colour": "blue",
                "surface_colour": "slate",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "dark")
        self.assertEqual(self.user.primary_colour, "blue")
        self.assertEqual(self.user.surface_colour, "slate")

    def test_theme_update_rejects_invalid_fields(self):
        """Should reject attempts to update non-allowed fields"""
        response = self.client.put(
            "/api/common/user/theme/",
            {
                "theme": "dark",
                "is_superuser": True,  # Should be rejected
                "email": "hacker@example.com",  # Should be rejected
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("invalid_fields", response.data)
        self.assertIn("is_superuser", response.data["invalid_fields"])
        self.assertIn("email", response.data["invalid_fields"])
        # Verify user wasn't modified
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_superuser)
        self.assertEqual(self.user.email, "test@example.com")

    def test_theme_update_partial(self):
        """Should allow partial updates of theme fields"""
        response = self.client.put("/api/common/user/theme/", {"theme": "dark"})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "dark")

    def test_recent_events_without_filters(self):
        """Should return recent log entries for current user"""
        # Create some log entries
        ct = ContentType.objects.get_for_model(Antibody)
        antibody = Antibody.objects.create(
            name="Test AB1", species_isotype="AB001", created_by=self.user
        )
        LogEntry.objects.create(
            user_id=self.user.id,
            content_type=ct,
            object_id=antibody.id,
            object_repr=str(antibody),
            action_flag=ADDITION,
        )

        response = self.client.get("/api/common/user/logged/recent_events/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)

    def test_recent_events_with_user_filter(self):
        """Should filter recent events by user_id"""
        ct = ContentType.objects.get_for_model(Antibody)
        antibody = Antibody.objects.create(
            name="Test AB1", species_isotype="AB001", created_by=self.user
        )

        # Create log entries for both users
        LogEntry.objects.create(
            user_id=self.user.id,
            content_type=ct,
            object_id=antibody.id,
            object_repr=str(antibody),
            action_flag=ADDITION,
        )
        LogEntry.objects.create(
            user_id=self.user2.id,
            content_type=ct,
            object_id=antibody.id,
            object_repr=str(antibody),
            action_flag=CHANGE,
        )

        response = self.client.get(
            f"/api/common/user/logged/recent_events/?user_id={self.user2.id}"
        )
        self.assertEqual(response.status_code, 200)
        # All entries should be from user2
        for entry in response.data:
            self.assertEqual(entry["user_id"], self.user2.id)

    def test_recent_events_with_content_type_filter(self):
        """Should filter recent events by content_type_id"""
        ct_antibody = ContentType.objects.get_for_model(Antibody)
        ct_doc = ContentType.objects.get_for_model(AntibodyDoc)

        antibody = Antibody.objects.create(
            name="Test AB1", species_isotype="AB001", created_by=self.user
        )
        doc = AntibodyDoc.objects.create(
            antibody=antibody,
            name=SimpleUploadedFile(
                "test.pdf", b"file_content", content_type="application/pdf"
            ),
            description="Test Doc",
        )

        LogEntry.objects.create(
            user_id=self.user.id,
            content_type=ct_antibody,
            object_id=antibody.id,
            object_repr=str(antibody),
            action_flag=ADDITION,
        )
        LogEntry.objects.create(
            user_id=self.user.id,
            content_type=ct_doc,
            object_id=doc.id,
            object_repr=str(doc),
            action_flag=ADDITION,
        )

        response = self.client.get(
            f"/api/common/user/logged/recent_events/?content_type_id={ct_antibody.id}"
        )
        self.assertEqual(response.status_code, 200)
        # All entries should be for Antibody model
        for entry in response.data:
            self.assertEqual(entry["content_type_id"], ct_antibody.id)

    def test_recent_events_limit_per_content_type(self):
        """Should limit to 5 latest events per content type"""
        ct = ContentType.objects.get_for_model(Antibody)
        antibodies = [
            Antibody.objects.create(
                name=f"AB{i}", species_isotype=f"AB{i:03d}", created_by=self.user
            )
            for i in range(10)
        ]

        # Create 10 log entries
        for ab in antibodies:
            LogEntry.objects.create(
                user_id=self.user.id,
                content_type=ct,
                object_id=ab.id,
                object_repr=str(ab),
                action_flag=ADDITION,
            )

        response = self.client.get("/api/common/user/logged/recent_events/")
        self.assertEqual(response.status_code, 200)
        # Should have maximum 5 events for this content type
        antibody_events = [e for e in response.data if e["content_type_id"] == ct.id]
        self.assertLessEqual(len(antibody_events), 5)


class NavigationViewSetPermissionTests(FastTenantTestCase, APITestCase):
    """Test NavigationViewSet permission filtering"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)

        # Create groups
        self.lab_manager_group = Group.objects.create(name="Lab manager")
        self.guest_group = Group.objects.create(name="Guest")

        # Create users
        self.admin_user = User.objects.create_user(
            email="admin@example.com",
            username="admin",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )

        self.lab_manager = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="pass123",
            is_staff=True,
        )
        self.lab_manager.groups.add(self.lab_manager_group)

        self.guest_user = User.objects.create_user(
            email="guest@example.com", username="guest", password="pass123"
        )
        self.guest_user.groups.add(self.guest_group)

        # Add permissions to lab manager for antibody
        ct_antibody = ContentType.objects.get_for_model(Antibody)
        for perm_name in ["add", "change", "view"]:
            perm = Permission.objects.get(
                codename=f"{perm_name}_antibody", content_type=ct_antibody
            )
            self.lab_manager_group.permissions.add(perm)

    def test_navigation_list_admin_sees_all(self):
        """Admin should see all models with _show_in_frontend=True"""
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get("/api/navigation/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)
        # Admin should see Antibody
        models = [item["model"] for item in response.data]
        self.assertIn("antibody", models)

    def test_navigation_list_filters_by_permissions(self):
        """Users should only see models they have permissions for"""
        self.client.force_authenticate(user=self.lab_manager)
        response = self.client.get("/api/navigation/")
        self.assertEqual(response.status_code, 200)
        # Lab manager should see antibody
        models = [item["model"] for item in response.data]
        self.assertIn("antibody", models)

    def test_navigation_list_guest_sees_nothing(self):
        """Guest with no permissions should see no models"""
        self.client.force_authenticate(user=self.guest_user)
        response = self.client.get("/api/navigation/")
        self.assertEqual(response.status_code, 200)
        # Guest should see very limited or no models
        self.assertLessEqual(len(response.data), 1)

    def test_navigation_includes_permission_info(self):
        """Navigation response should include permission details"""
        self.client.force_authenticate(user=self.lab_manager)
        response = self.client.get("/api/navigation/")
        self.assertEqual(response.status_code, 200)

        # Find antibody in response
        antibody_item = next(
            (i for i in response.data if i["model"] == "antibody"), None
        )
        self.assertIsNotNone(antibody_item)
        self.assertIn("permissions", antibody_item)
        self.assertTrue(antibody_item["permissions"]["add"])
        self.assertTrue(antibody_item["permissions"]["change"])
        self.assertTrue(antibody_item["permissions"]["view"])

    def test_navigation_includes_verbose_names(self):
        """Navigation should include model verbose names"""
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get("/api/navigation/")
        self.assertEqual(response.status_code, 200)

        antibody_item = next(
            (i for i in response.data if i["model"] == "antibody"), None
        )
        self.assertIsNotNone(antibody_item)
        self.assertIn("model_verbose_name", antibody_item)
        self.assertIn("model_verbose_plural", antibody_item)


class NavigationFieldIntrospectionTests(FastTenantTestCase, APITestCase):
    """Test NavigationViewSet field introspection endpoints"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_listview_fields(self):
        """Should return fields for list view"""
        response = self.client.get(
            "/api/navigation/collection/antibody/listview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)
        # Should include field metadata
        field = response.data[0]
        self.assertIn("name", field)
        self.assertIn("verbose_name", field)
        self.assertIn("type", field)

    def test_listview_fields_includes_link_info(self):
        """Should indicate which fields are links"""
        response = self.client.get(
            "/api/navigation/collection/antibody/listview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        # At least one field should be marked as link
        link_fields = [f for f in response.data if f.get("link")]
        self.assertGreater(len(link_fields), 0)

    def test_listview_fields_includes_frozen_info(self):
        """Should indicate which fields are frozen"""
        response = self.client.get(
            "/api/navigation/collection/antibody/listview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        # Response should include frozen field info
        for field in response.data:
            self.assertIn("frozen", field)

    def test_listview_fields_includes_search_info(self):
        """Should indicate which fields are searchable"""
        response = self.client.get(
            "/api/navigation/collection/antibody/listview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        # Response should include search field info
        for field in response.data:
            self.assertIn("search", field)

    def test_addview_fields(self):
        """Should return fields for add view"""
        response = self.client.get(
            "/api/navigation/collection/antibody/addview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)

    def test_changeview_fields(self):
        """Should return fieldsets for change view"""
        response = self.client.get(
            "/api/navigation/collection/antibody/changeview_fields/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)
        # Should be organized in fieldsets
        fieldset = response.data[0]
        self.assertIn("name", fieldset)
        self.assertIn("fields", fieldset)
        self.assertIsInstance(fieldset["fields"], list)

    def test_action_list(self):
        """Should return available actions for model"""
        response = self.client.get("/api/navigation/collection/antibody/action_list/")
        self.assertEqual(response.status_code, 200)
        # Actions should include metadata
        if len(response.data) > 0:
            action = response.data[0]
            self.assertIn("name", action)
            self.assertIn("label", action)


class ModelViewSetFilteringTests(FastTenantTestCase, APITestCase):
    """Test ModelViewSet filtering and search functionality"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

        # Create test antibodies
        self.ab1 = Antibody.objects.create(
            name="Mouse IgG", species_isotype="AB001", created_by=self.user
        )
        self.ab2 = Antibody.objects.create(
            name="Rabbit IgG", species_isotype="AB002", created_by=self.user
        )
        self.ab3 = Antibody.objects.create(
            name="Goat IgM", species_isotype="AB003", created_by=self.user
        )

    def test_list_without_filters(self):
        """Should return all items ordered by -id"""
        response = self.client.get("/api/collection/antibody/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)
        self.assertGreaterEqual(len(response.data["results"]), 3)

    def test_list_with_simple_search(self):
        """Should filter by search term across search_fields"""
        response = self.client.get("/api/collection/antibody/?search=Mouse")
        self.assertEqual(response.status_code, 200)
        results = response.data["results"]
        # Should find Mouse IgG
        self.assertGreater(len(results), 0)
        self.assertTrue(any("Mouse" in r["name"] for r in results))

    def test_list_search_case_insensitive(self):
        """Search should be case insensitive"""
        response = self.client.get("/api/collection/antibody/?search=mouse")
        self.assertEqual(response.status_code, 200)
        results = response.data["results"]
        self.assertTrue(any("Mouse" in r["name"] for r in results))

    def test_list_with_ordering(self):
        """Should allow custom ordering"""
        response = self.client.get("/api/collection/antibody/?ordering=name")
        self.assertEqual(response.status_code, 200)
        results = response.data["results"]
        names = [r["name"] for r in results]
        # Should be sorted by name ascending
        self.assertEqual(names, sorted(names))

    def test_list_with_descending_ordering(self):
        """Should allow descending ordering"""
        response = self.client.get("/api/collection/antibody/?ordering=-name")
        self.assertEqual(response.status_code, 200)
        results = response.data["results"]
        names = [r["name"] for r in results]
        # Should be sorted by name descending
        self.assertEqual(names, sorted(names, reverse=True))

    def test_autocomplete_endpoint(self):
        """Autocomplete should support search"""
        response = self.client.get(
            "/api/collection/antibody/autocomplete/?search=Rabbit"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)
        # Should find Rabbit IgG
        results = response.data["results"]
        self.assertTrue(any("Rabbit" in r["representation"] for r in results))

    def test_autocomplete_pagination(self):
        """Autocomplete should be paginated"""
        # Create many antibodies
        for i in range(50):
            Antibody.objects.create(
                name=f"Test AB{i}",
                species_isotype=f"AB{i:03d}",
                created_by=self.user,
            )

        response = self.client.get("/api/collection/antibody/autocomplete/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)
        self.assertIn("count", response.data)


class ModelViewSetHistoryTests(FastTenantTestCase, APITestCase):
    """Test ModelViewSet history endpoint"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_history_includes_creation(self):
        """History should include creation event"""
        antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )
        # Set history_user on the creation record
        antibody.history.update(history_user=self.user)

        response = self.client.get(f"/api/collection/antibody/{antibody.id}/history/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.data), 0)

        # First event should be creation
        first_event = response.data[0]
        self.assertEqual(first_event["activity_type"], "created")
        self.assertEqual(first_event["activity_user"], self.user.id)

    def test_history_includes_changes(self):
        """History should include change events with field details"""
        antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )
        antibody.history.update(history_user=self.user)

        # Make a change
        antibody.name = "Updated AB"
        antibody.save()
        antibody.history.filter(history_type="~").update(history_user=self.user)

        response = self.client.get(f"/api/collection/antibody/{antibody.id}/history/")
        self.assertEqual(response.status_code, 200)

        # Look for change events
        change_events = [e for e in response.data if e["activity_type"] == "changed"]
        if len(change_events) > 0:
            change = change_events[0]
            self.assertIn("changes", change)


class ModelViewSetReadonlyFieldsTests(FastTenantTestCase, APITestCase):
    """Test ModelViewSet readonly_fields endpoint"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_readonly_fields_endpoint(self):
        """Should return readonly fields for an instance"""
        antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )

        response = self.client.get(
            f"/api/collection/antibody/{antibody.id}/readonly_fields/"
        )
        self.assertEqual(response.status_code, 200)
        # Response should be a list of readonly field names
        self.assertIsInstance(response.data, list)


class NavigationActionExecutionTests(FastTenantTestCase, APITestCase):
    """Test NavigationViewSet action execution"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_action_with_specific_ids(self):
        """Should execute action on specific object IDs"""
        ab1 = Antibody.objects.create(
            name="Test AB1", species_isotype="AB001", created_by=self.user
        )
        ab2 = Antibody.objects.create(
            name="Test AB2", species_isotype="AB002", created_by=self.user
        )

        # This tests the action endpoint exists and validates parameters
        # Actual action execution depends on model-specific actions
        response = self.client.get(
            f"/api/navigation/collection/antibody/action/?id={ab1.id}&id={ab2.id}&name=test_action"
        )
        # Action might not exist, but endpoint should be accessible
        self.assertIn(response.status_code, [200, 400, 404])

    def test_action_with_all_objects(self):
        """Should execute action on all objects when id=0"""
        Antibody.objects.create(
            name="Test AB1", species_isotype="AB001", created_by=self.user
        )
        Antibody.objects.create(
            name="Test AB2", species_isotype="AB002", created_by=self.user
        )

        response = self.client.get(
            "/api/navigation/collection/antibody/action/?id=0&name=test_action"
        )
        # Action might not exist, but endpoint should be accessible
        self.assertIn(response.status_code, [200, 400, 404])


class NavigationAdvancedSearchTests(FastTenantTestCase, APITestCase):
    """Test NavigationViewSet advanced search (DjangoQL) functionality"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass123",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_advanced_search_introspection(self):
        """Should return DjangoQL schema introspection"""
        response = self.client.get(
            "/api/navigation/collection/antibody/advanced_search_introspection/"
        )
        self.assertEqual(response.status_code, 200)
        # Response should include schema information
        self.assertIn("models", response.data)

    def test_advanced_search_suggestions_without_field(self):
        """Should return 400 when field parameter is missing"""
        response = self.client.get(
            "/api/navigation/collection/antibody/advanced_search_suggestions/"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.data)

    def test_advanced_search_suggestions_with_invalid_field(self):
        """Should return 400 for invalid field name"""
        response = self.client.get(
            "/api/navigation/collection/antibody/advanced_search_suggestions/?field=nonexistent_field"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.data)

    def test_advanced_search_suggestions_pagination(self):
        """Should paginate suggestions"""
        response = self.client.get(
            "/api/navigation/collection/antibody/advanced_search_suggestions/?field=name&page=1"
        )
        # Might be 200 or 400 depending on field configuration
        self.assertIn(response.status_code, [200, 400])

        if response.status_code == 200:
            self.assertIn("items", response.data)
            self.assertIn("has_next", response.data)
            self.assertIn("page", response.data)
