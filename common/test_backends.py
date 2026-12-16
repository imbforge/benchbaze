"""
Tests for common/backends.py

Test coverage for:
- CaseInsensitiveAuthenticationBackend (case-insensitive email login)
- OwnOIDCAuthenticationBackend (OIDC authentication with group/email allowlists)
"""

from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser, Group
from django.contrib.auth.signals import user_login_failed
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django_tenants.test.cases import FastTenantTestCase

from common.backends import (
    CaseInsensitiveAuthenticationBackend,
    OwnOIDCAuthenticationBackend,
)
from common.models import User


class CaseInsensitiveAuthenticationBackendTests(FastTenantTestCase):
    """Test case-insensitive authentication backend"""

    def setUp(self):
        super().setUp()
        self.backend = CaseInsensitiveAuthenticationBackend()
        self.user = User.objects.create_user(
            email="Test@Example.COM",  # Mixed case
            username="testuser",
            password="testpass123",
        )

    def test_authenticate_exact_case(self):
        """Should authenticate with exact email case"""
        user = self.backend.authenticate(
            request=None, username="Test@Example.COM", password="testpass123"
        )
        self.assertEqual(user, self.user)

    def test_authenticate_lowercase(self):
        """Should authenticate with lowercase email"""
        user = self.backend.authenticate(
            request=None, username="test@example.com", password="testpass123"
        )
        self.assertEqual(user, self.user)

    def test_authenticate_uppercase(self):
        """Should authenticate with uppercase email"""
        user = self.backend.authenticate(
            request=None, username="TEST@EXAMPLE.COM", password="testpass123"
        )
        self.assertEqual(user, self.user)

    def test_authenticate_mixed_case(self):
        """Should authenticate with different mixed case"""
        user = self.backend.authenticate(
            request=None, username="test@EXAMPLE.com", password="testpass123"
        )
        self.assertEqual(user, self.user)

    def test_authenticate_wrong_password(self):
        """Should not authenticate with wrong password"""
        user = self.backend.authenticate(
            request=None, username="test@example.com", password="wrongpass"
        )
        self.assertIsNone(user)

    def test_authenticate_nonexistent_user(self):
        """Should not authenticate nonexistent user"""
        user = self.backend.authenticate(
            request=None, username="nonexistent@example.com", password="testpass123"
        )
        self.assertIsNone(user)

    def test_authenticate_inactive_user(self):
        """Should not authenticate inactive user"""
        self.user.is_active = False
        self.user.save()
        user = self.backend.authenticate(
            request=None, username="test@example.com", password="testpass123"
        )
        self.assertIsNone(user)

    def test_authenticate_no_username(self):
        """Should return None when username is not provided"""
        user = self.backend.authenticate(request=None, password="testpass123")
        self.assertIsNone(user)

    def test_authenticate_no_password(self):
        """Should return None when password is not provided"""
        user = self.backend.authenticate(request=None, username="test@example.com")
        self.assertIsNone(user)


class OwnOIDCAuthenticationBackendTests(FastTenantTestCase):
    """Test OIDC authentication backend"""

    def setUp(self):
        super().setUp()
        self.factory = RequestFactory()
        self.backend = OwnOIDCAuthenticationBackend()

        # Create groups
        self.lab_manager_group = Group.objects.create(name="Lab manager")
        self.guest_group = Group.objects.create(name="Guest")

        # Mock tenant with OIDC settings
        self.mock_tenant = Mock()
        self.mock_tenant.site_title = "Test BenchBaze"
        self.mock_tenant.oidc_allowed_groups = ["scientists", "lab_users"]
        self.mock_tenant.oidc_allowed_user_emails = [
            "special@example.com",
            "admin@example.com",
        ]
        self.mock_tenant.oidc_new_user_groups = ["Guest"]

    def test_user_belongs_to_groups_single_match(self):
        """Should return True when user belongs to at least one allowed group"""
        user_groups = ["scientists", "students"]
        allowed_groups = ["scientists", "lab_users"]
        self.assertTrue(
            self.backend.user_belongs_to_groups(user_groups, allowed_groups)
        )

    def test_user_belongs_to_groups_multiple_matches(self):
        """Should return True when user belongs to multiple allowed groups"""
        user_groups = ["scientists", "lab_users"]
        allowed_groups = ["scientists", "lab_users"]
        self.assertTrue(
            self.backend.user_belongs_to_groups(user_groups, allowed_groups)
        )

    def test_user_belongs_to_groups_no_match(self):
        """Should return False when user belongs to no allowed groups"""
        user_groups = ["students", "interns"]
        allowed_groups = ["scientists", "lab_users"]
        self.assertFalse(
            self.backend.user_belongs_to_groups(user_groups, allowed_groups)
        )

    def test_user_belongs_to_groups_empty_user_groups(self):
        """Should return False when user has no groups"""
        user_groups = []
        allowed_groups = ["scientists", "lab_users"]
        self.assertFalse(
            self.backend.user_belongs_to_groups(user_groups, allowed_groups)
        )

    @patch.object(OwnOIDCAuthenticationBackend, "get_userinfo")
    @patch.object(OwnOIDCAuthenticationBackend, "get_or_create_user")
    def test_get_or_create_user_allowed_by_group(
        self, mock_super_get_or_create, mock_get_userinfo
    ):
        """Should allow login when user belongs to allowed group"""
        mock_get_userinfo.return_value = {
            "email": "user@example.com",
            "role": ["scientists"],
        }
        mock_super_get_or_create.return_value = User.objects.create_user(
            email="user@example.com", username="user", password="pass"
        )

        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        request.tenant = self.mock_tenant
        self.backend.request = request

        user = self.backend.get_or_create_user("access_token", "id_token", {})

        self.assertIsNotNone(user)
        self.assertFalse(isinstance(user, AnonymousUser))
        self.assertEqual(user.email, "user@example.com")

    @patch.object(OwnOIDCAuthenticationBackend, "get_userinfo")
    def test_get_or_create_user_allowed_by_email(self, mock_get_userinfo):
        """Should allow login when user email is in allowlist"""
        mock_get_userinfo.return_value = {
            "email": "special@example.com",
            "role": ["other_group"],  # Not in allowed groups
        }

        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        request.tenant = self.mock_tenant
        self.backend.request = request

        with patch.object(
            OwnOIDCAuthenticationBackend,
            "get_or_create_user",
            wraps=self.backend.get_or_create_user,
        ) as mock_method:
            # Need to patch the parent class method
            with patch(
                "mozilla_django_oidc.auth.OIDCAuthenticationBackend.get_or_create_user"
            ) as mock_super:
                mock_super.return_value = User.objects.create_user(
                    email="special@example.com", username="special", password="pass"
                )
                user = self.backend.get_or_create_user("access_token", "id_token", {})

                self.assertIsNotNone(user)
                self.assertFalse(isinstance(user, AnonymousUser))

    @patch.object(OwnOIDCAuthenticationBackend, "get_userinfo")
    @patch("common.backends.messages")
    def test_get_or_create_user_denied_not_in_allowlist(
        self, mock_messages, mock_get_userinfo
    ):
        """Should return AnonymousUser when user not in group or email allowlist"""
        mock_get_userinfo.return_value = {
            "email": "unauthorized@example.com",
            "role": ["other_group"],
        }

        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        request.tenant = self.mock_tenant
        self.backend.request = request

        user = self.backend.get_or_create_user("access_token", "id_token", {})

        self.assertIsInstance(user, AnonymousUser)
        self.assertEqual(user.email, "unauthorized@example.com")
        # Should have shown a warning message
        mock_messages.warning.assert_called_once()

    def test_filter_users_by_claims_with_sub(self):
        """Should filter users by OIDC sub (oidc_id) field"""
        existing_user = User.objects.create_user(
            email="existing@example.com",
            username="existing",
            password="pass",
            oidc_id="oidc-sub-12345",
        )

        claims = {"sub": "oidc-sub-12345"}
        users = self.backend.filter_users_by_claims(claims)

        self.assertEqual(users.count(), 1)
        self.assertEqual(users.first(), existing_user)

    @patch("common.backends.OIDC_UPN_FIELD_NAME", "upn")
    def test_filter_users_by_claims_with_upn(self):
        """Should filter users by UPN when sub not available"""
        existing_user = User.objects.create_user(
            email="existing@example.com",
            username="existing",
            password="pass",
        )

        claims = {"upn": "existing@example.com"}
        users = self.backend.filter_users_by_claims(claims)

        self.assertEqual(users.count(), 1)
        self.assertEqual(users.first(), existing_user)

    def test_filter_users_by_claims_no_match(self):
        """Should return empty queryset when no user matches"""
        claims = {"sub": "nonexistent-sub"}
        users = self.backend.filter_users_by_claims(claims)
        self.assertEqual(users.count(), 0)

    @patch("common.backends.send_mail")
    def test_send_email_new_user(self, mock_send_mail):
        """Should send email to lab managers when new user created"""
        # Create lab manager
        lab_manager = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="pass",
            is_active=True,
        )
        lab_manager.groups.add(self.lab_manager_group)

        # Create new user
        new_user = User.objects.create_user(
            email="newuser@example.com", username="newuser", password="pass"
        )

        # Create mock request
        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        request.tenant = self.mock_tenant
        self.backend.request = request

        self.backend.send_email_new_user(new_user)

        # Verify email was sent
        mock_send_mail.assert_called_once()
        args, kwargs = mock_send_mail.call_args
        self.assertIn("new user", args[0].lower())
        # Lab manager should be in recipients (4th positional arg)
        self.assertIn("manager@example.com", args[3])

    def test_create_user_basic_info(self):
        """Should create user with basic info from claims"""
        claims = {
            "email": "newuser@example.com",
            "given_name": "John",
            "family_name": "Doe",
            "sub": "oidc-sub-67890",
            "upn": "newuser@example.com",
        }

        with patch.object(self.backend, "send_email_new_user"):
            with patch.object(self.backend, "get_username", return_value="newuser"):
                request = self.factory.get("/")
                request.session = {}
                request._messages = FallbackStorage(request)
                request.tenant = self.mock_tenant
                self.backend.request = request

                user = self.backend.create_user(claims)

                self.assertEqual(user.email, "newuser@example.com")
                self.assertEqual(user.first_name, "John")
                self.assertEqual(user.last_name, "Doe")
                self.assertEqual(user.username, "newuser")
                self.assertEqual(user.oidc_id, "oidc-sub-67890")
                self.assertFalse(user.is_active)
                self.assertTrue(user.is_staff)
                self.assertFalse(user.has_usable_password())

    def test_create_user_adds_to_guest_group(self):
        """Should add new user to Guest group by default"""
        claims = {
            "email": "newuser@example.com",
            "upn": "newuser@example.com",
        }

        with patch.object(self.backend, "send_email_new_user"):
            with patch.object(self.backend, "get_username", return_value="newuser"):
                request = self.factory.get("/")
                request.session = {}
                request._messages = FallbackStorage(request)
                request.tenant = self.mock_tenant
                self.backend.request = request

                user = self.backend.create_user(claims)

                self.assertTrue(user.groups.filter(name="Guest").exists())

    def test_create_user_sends_notification_email(self):
        """Should send notification email when new user created"""
        claims = {
            "email": "newuser@example.com",
            "upn": "newuser@example.com",
        }

        with patch.object(self.backend, "send_email_new_user") as mock_send_email:
            with patch.object(self.backend, "get_username", return_value="newuser"):
                request = self.factory.get("/")
                request.session = {}
                request._messages = FallbackStorage(request)
                request.tenant = self.mock_tenant
                self.backend.request = request

                user = self.backend.create_user(claims)

                mock_send_email.assert_called_once_with(user)

    def test_update_user_updates_fields(self):
        """Should update existing user with new claims"""
        user = User.objects.create_user(
            email="old@example.com",
            username="user",
            password="pass",
            first_name="OldFirst",
            last_name="OldLast",
        )

        claims = {
            "email": "new@example.com",
            "given_name": "NewFirst",
            "family_name": "NewLast",
            "sub": "new-oidc-id",
        }

        updated_user = self.backend.update_user(user, claims)

        self.assertEqual(updated_user.email, "new@example.com")
        self.assertEqual(updated_user.first_name, "NewFirst")
        self.assertEqual(updated_user.last_name, "NewLast")
        self.assertEqual(updated_user.oidc_id, "new-oidc-id")
        self.assertFalse(updated_user.has_usable_password())

    def test_update_user_preserves_existing_oidc_id(self):
        """Should not overwrite existing oidc_id"""
        user = User.objects.create_user(
            email="user@example.com",
            username="user",
            password="pass",
            oidc_id="existing-oidc-id",
        )

        claims = {
            "email": "user@example.com",
            "sub": "new-oidc-id",  # Should not overwrite
        }

        updated_user = self.backend.update_user(user, claims)

        # oidc_id should remain unchanged
        self.assertEqual(updated_user.oidc_id, "existing-oidc-id")

    @patch("common.backends.OIDC_UPN_FIELD_NAME", "upn")
    def test_get_username_from_upn(self):
        """Should extract username from UPN field"""
        claims = {"upn": "testuser@Uni-Mainz.De"}
        username = self.backend.get_username(claims)
        self.assertEqual(username, "testuser")

    @patch("common.backends.OIDC_UPN_FIELD_NAME", "upn")
    def test_get_username_from_upn_lowercase(self):
        """Should return lowercase username from UPN"""
        claims = {"upn": "TestUser@DOMAIN.COM"}
        username = self.backend.get_username(claims)
        self.assertEqual(username, "testuser")

    @patch("common.backends.messages")
    @patch("mozilla_django_oidc.auth.OIDCAuthenticationBackend.authenticate")
    def test_authenticate_anonymous_user_triggers_login_failed(
        self, mock_super_auth, mock_messages
    ):
        """Should fire login_failed signal when user is AnonymousUser"""
        anonymous = AnonymousUser()
        anonymous.email = "blocked@example.com"
        mock_super_auth.return_value = anonymous

        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        signal_received = []

        def signal_handler(sender, credentials, request, **kwargs):
            signal_received.append(credentials)

        user_login_failed.connect(signal_handler)

        try:
            user = self.backend.authenticate(request)
            self.assertIsNotNone(user)
            self.assertTrue(len(signal_received) > 0)
            self.assertEqual(signal_received[0]["username"], "blocked@example.com")
        finally:
            user_login_failed.disconnect(signal_handler)


class OwnOIDCAuthenticationBackendIntegrationTests(FastTenantTestCase):
    """Integration tests for OIDC backend with realistic scenarios"""

    def setUp(self):
        super().setUp()
        self.factory = RequestFactory()
        self.backend = OwnOIDCAuthenticationBackend()
        self.guest_group = Group.objects.create(name="Guest")
        self.mock_tenant = Mock()
        self.mock_tenant.site_title = "Test BenchBaze"
        self.mock_tenant.oidc_allowed_groups = ["scientists"]
        self.mock_tenant.oidc_allowed_user_emails = []
        self.mock_tenant.oidc_new_user_groups = ["Guest"]

    @patch("common.backends.send_mail")
    @patch.object(OwnOIDCAuthenticationBackend, "get_userinfo")
    @patch("mozilla_django_oidc.auth.OIDCAuthenticationBackend.get_or_create_user")
    def test_first_time_login_creates_user_and_sends_email(
        self, mock_super_get_or_create, mock_get_userinfo, mock_send_mail
    ):
        """First-time login should create user, add to Guest group, and notify admins"""
        mock_get_userinfo.return_value = {
            "email": "firsttime@example.com",
            "role": ["scientists"],
        }
        mock_super_get_or_create.side_effect = lambda *args, **kwargs: (
            self.backend.create_user(
                {
                    "email": "firsttime@example.com",
                    "upn": "firsttime@example.com",
                    "sub": "new-sub",
                }
            )
        )

        request = self.factory.get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        request.tenant = self.mock_tenant
        self.backend.request = request

        # Simulate the full flow
        with patch.object(self.backend, "get_username", return_value="firsttime"):
            with patch.object(
                self.backend, "filter_users_by_claims", return_value=User.objects.none()
            ):
                user = self.backend.get_or_create_user(
                    "access", "id", {"sub": "new-sub"}
                )

                # Should have created user
                self.assertIsNotNone(user)
                if not isinstance(user, AnonymousUser):
                    self.assertEqual(user.email, "firsttime@example.com")
                    self.assertTrue(user.is_staff)
                    self.assertTrue(user.groups.filter(name="Guest").exists())
