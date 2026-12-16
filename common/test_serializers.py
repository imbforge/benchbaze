"""
Tests for common/serializers.py

Test coverage for:
- DynamicModelSerializer (build_model_serializer)
- UserSerializer and UserLoggedSerializer
- LogEntrySerializer
- NavigationSerializer
- ListSerializer and ItemSerializer
"""

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django_tenants.test.cases import FastTenantTestCase
from rest_framework import serializers
from rest_framework.test import APITestCase

from collection.antibody.models import Antibody
from common.models import User
from common.serializers import (
    ListSerializer,
    LogEntrySerializer,
    NavigationSerializer,
    UserLoggedSerializer,
    UserSerializer,
    build_model_serializer,
)
from tenants.utils import TenantAPIClient


class BuildModelSerializerTests(FastTenantTestCase):
    """Test dynamic serializer generation"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(email="test@example.com")
        self.antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )

    def test_build_model_serializer_basic(self):
        """Should create serializer with specified fields"""
        SerializerClass = build_model_serializer(
            Antibody, ListSerializer, ["id", "name", "species_isotype"]
        )

        serializer = SerializerClass(self.antibody)
        data = serializer.data

        self.assertIn("id", data)
        self.assertIn("name", data)
        self.assertIn("species_isotype", data)
        self.assertIn("representation", data)  # Always added

    def test_build_model_serializer_includes_representation(self):
        """Should always include representation field"""
        SerializerClass = build_model_serializer(Antibody, ListSerializer, ["id"])

        serializer = SerializerClass(self.antibody)
        data = serializer.data

        self.assertIn("representation", data)
        self.assertEqual(data["representation"], str(self.antibody))

    def test_build_model_serializer_respects_field_list(self):
        """Should only include specified fields plus representation"""
        SerializerClass = build_model_serializer(
            Antibody, ListSerializer, ["id", "name"]
        )

        serializer = SerializerClass(self.antibody)
        data = serializer.data

        # Should have id, name, and representation
        self.assertIn("id", data)
        self.assertIn("name", data)
        self.assertIn("representation", data)
        # Should not have species_isotype
        self.assertNotIn("species_isotype", data)

    def test_build_model_serializer_multiple_instances(self):
        """Should serialize multiple instances"""
        ab2 = Antibody.objects.create(
            name="Test AB2", species_isotype="AB002", created_by=self.user
        )
        SerializerClass = build_model_serializer(
            Antibody, ListSerializer, ["id", "name"]
        )

        serializer = SerializerClass([self.antibody, ab2], many=True)
        data = serializer.data

        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["name"], "Test AB")
        self.assertEqual(data[1]["name"], "Test AB2")


class UserSerializerTests(FastTenantTestCase):
    """Test UserSerializer"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="testpass123",
            first_name="Test",
            last_name="User",
        )

    def test_serializer_includes_basic_fields(self):
        """Should include all basic user fields"""
        serializer = UserSerializer(self.user)
        data = serializer.data

        self.assertEqual(data["id"], self.user.id)
        self.assertEqual(data["username"], "testuser")
        self.assertEqual(data["email"], "test@example.com")
        self.assertEqual(data["first_name"], "Test")
        self.assertEqual(data["last_name"], "User")
        self.assertTrue(data["is_active"])

    def test_serializer_includes_representation(self):
        """Should include representation field"""
        serializer = UserSerializer(self.user)
        data = serializer.data

        self.assertIn("representation", data)
        self.assertEqual(data["representation"], str(self.user))

    def test_all_fields_readonly(self):
        """All fields should be read-only"""
        serializer = UserSerializer(self.user)

        for field_name in [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
        ]:
            self.assertTrue(serializer.fields[field_name].read_only)

    def test_serializer_multiple_users(self):
        """Should serialize multiple users"""
        user2 = User.objects.create_user(
            email="test2@example.com", username="testuser2", password="pass"
        )

        serializer = UserSerializer([self.user, user2], many=True)
        data = serializer.data

        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["username"], "testuser")
        self.assertEqual(data[1]["username"], "testuser2")


class UserLoggedSerializerTests(FastTenantTestCase):
    """Test UserLoggedSerializer (extends UserSerializer with theme fields)"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="testpass123",
            theme="dark",
            primary_colour="blue",
            surface_colour="slate",
        )

    def test_serializer_includes_theme_fields(self):
        """Should include theme-related fields"""
        serializer = UserLoggedSerializer(self.user)
        data = serializer.data

        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["primary_colour"], "blue")
        self.assertEqual(data["surface_colour"], "slate")

    def test_serializer_includes_base_fields(self):
        """Should include all UserSerializer fields"""
        serializer = UserLoggedSerializer(self.user)
        data = serializer.data

        self.assertIn("id", data)
        self.assertIn("username", data)
        self.assertIn("email", data)
        self.assertIn("representation", data)

    def test_username_and_email_not_required(self):
        """Username and email should not be required (for theme updates)"""
        serializer = UserLoggedSerializer(self.user)

        self.assertFalse(serializer.fields["username"].required)
        self.assertFalse(serializer.fields["email"].required)

    def test_partial_update_theme_only(self):
        """Should allow updating theme without username/email"""
        serializer = UserLoggedSerializer(
            self.user, data={"theme": "light"}, partial=True
        )

        self.assertTrue(serializer.is_valid())
        serializer.save()
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "light")

    def test_partial_update_colors_only(self):
        """Should allow updating colors without username/email"""
        serializer = UserLoggedSerializer(
            self.user,
            data={"primary_colour": "red", "surface_colour": "gray"},
            partial=True,
        )

        self.assertTrue(serializer.is_valid())
        serializer.save()
        self.user.refresh_from_db()
        self.assertEqual(self.user.primary_colour, "red")
        self.assertEqual(self.user.surface_colour, "gray")


class LogEntrySerializerTests(FastTenantTestCase):
    """Test LogEntrySerializer"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="test@example.com", username="testuser", password="pass"
        )
        self.antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )
        self.content_type = ContentType.objects.get_for_model(Antibody)

        self.log_entry = LogEntry.objects.create(
            user_id=self.user.id,
            content_type=self.content_type,
            object_id=self.antibody.id,
            object_repr=str(self.antibody),
            action_flag=ADDITION,
        )

    def test_serializer_basic_fields(self):
        """Should include basic LogEntry fields"""
        serializer = LogEntrySerializer(self.log_entry)
        data = serializer.data

        self.assertIn("id", data)
        self.assertIn("representation", data)
        self.assertIn("action_flag", data)
        self.assertIn("user", data)
        self.assertIn("content_type", data)
        self.assertIn("action_time", data)

    def test_id_returns_object_id(self):
        """ID field should return object_id not LogEntry id"""
        serializer = LogEntrySerializer(self.log_entry)
        data = serializer.data

        self.assertEqual(int(data["id"]), self.antibody.id)

    def test_representation_from_existing_object(self):
        """Should get representation from actual object when it exists"""
        serializer = LogEntrySerializer(self.log_entry)
        data = serializer.data

        # Should use object's string representation
        self.assertIn(str(self.antibody), data["representation"])

    def test_representation_fallback_for_deleted_object(self):
        """Should fallback to object_repr when object deleted"""
        object_repr = str(self.antibody)
        self.antibody.delete()

        serializer = LogEntrySerializer(self.log_entry)
        data = serializer.data

        # Should use stored object_repr
        self.assertEqual(data["representation"], object_repr)


class NavigationSerializerTests(FastTenantTestCase, APITestCase):
    """Test NavigationSerializer"""

    def setUp(self):
        super().setUp()
        self.client = TenantAPIClient(self.tenant)
        self.user = User.objects.create_user(
            email="test@example.com",
            username="testuser",
            password="pass",
            is_staff=True,
            is_superuser=True,
        )

        self.content_type = ContentType.objects.get_for_model(Antibody)
        # Add attributes that NavigationViewSet adds
        self.content_type.model_name = "Antibody"
        self.content_type.model_verbose_name = "Antibody"
        self.content_type.model_verbose_plural = "Antibodies"
        self.content_type.app_verbose_name = "Collection"
        self.content_type.permissions = {
            "add": True,
            "change": True,
            "view": True,
        }

    def test_serializer_includes_all_fields(self):
        """Should include all navigation fields"""
        serializer = NavigationSerializer(self.content_type)
        data = serializer.data

        self.assertIn("id", data)
        self.assertIn("app_label", data)
        self.assertIn("app_verbose_name", data)
        self.assertIn("model_class_name", data)
        self.assertIn("model_verbose_name", data)
        self.assertIn("model_verbose_plural", data)
        self.assertIn("permissions", data)

    def test_model_names_from_attributes(self):
        """Should get model names from added attributes"""
        serializer = NavigationSerializer(self.content_type)
        data = serializer.data

        self.assertEqual(data["model_class_name"], "Antibody")
        self.assertEqual(data["model_verbose_name"], "Antibody")
        self.assertEqual(data["model_verbose_plural"], "Antibodies")

    def test_app_verbose_name_from_attribute(self):
        """Should get app verbose name from added attribute"""
        serializer = NavigationSerializer(self.content_type)
        data = serializer.data

        self.assertEqual(data["app_verbose_name"], "Collection")

    def test_permissions_from_attribute(self):
        """Should get permissions from added attribute"""
        serializer = NavigationSerializer(self.content_type)
        data = serializer.data

        self.assertEqual(data["permissions"]["add"], True)
        self.assertEqual(data["permissions"]["change"], True)
        self.assertEqual(data["permissions"]["view"], True)


class ListSerializerTests(FastTenantTestCase):
    """Test ListSerializer custom representation logic"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(email="test@example.com")
        self.antibody = Antibody.objects.create(
            name="Test AB", species_isotype="AB001", created_by=self.user
        )

    def test_serializer_basic_representation(self):
        """Should serialize basic fields"""
        SerializerClass = build_model_serializer(
            Antibody, ListSerializer, ["id", "name"]
        )
        serializer = SerializerClass(self.antibody)
        data = serializer.data

        self.assertEqual(data["id"], self.antibody.id)
        self.assertEqual(data["name"], "Test AB")

    def test_to_representation_approval_formatted(self):
        """Should call approval_formatted() when approval field present"""

        # Create a simple test serializer with approval field
        class TestListSerializer(ListSerializer):
            approval = serializers.CharField()

            class Meta:
                model = Antibody
                fields = ["id", "approval"]

        # Create mock instance with approval_formatted method
        class MockInstance:
            id = 1
            approval = "pending"

            def approval_formatted(self):
                return "Pending approval"

        mock_instance = MockInstance()
        serializer = TestListSerializer(mock_instance)
        data = serializer.data

        # If approval field is in data, it should be formatted
        if "approval" in data:
            self.assertEqual(data["approval"], "Pending approval")
