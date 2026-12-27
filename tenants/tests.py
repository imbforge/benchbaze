import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.test import TransactionTestCase
from django_tenants.utils import schema_context, schema_exists

from tenants.models import Domain, Tenant


@patch.dict(
    os.environ,
    {
        "DJANGO_SUPERUSER_EMAIL": "admin@example.com",
        "DJANGO_SUPERUSER_PASSWORD": "Example-test-password-35!",
    },
)
class CreateDefaultTenantTests(TransactionTestCase):
    def tearDown(self):
        with schema_context("public"):
            for tenant in Tenant.objects.filter(
                schema_name__in=("benchbaze", "existing")
            ):
                tenant.delete(force_drop=True)
        super().tearDown()

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "localhost"})
    def test_creates_tenant_and_superuser_only_once(self):
        call_command("create_default_tenant", verbosity=0, stdout=StringIO())
        tenant = Tenant.objects.get(schema_name="benchbaze")
        self.assertTrue(schema_exists(tenant.schema_name))
        self.assertEqual(tenant.domains.get(is_primary=True).domain, "localhost")
        with schema_context(tenant.schema_name):
            admin = get_user_model().objects.get(is_superuser=True)
            self.assertEqual(admin.email, "admin@example.com")
            self.assertTrue(admin.is_staff)
            self.assertTrue(admin.check_password("Example-test-password-35!"))

        with patch.dict(
            os.environ,
            {
                "DEFAULT_TENANT_DOMAIN": "other.example.com",
                "DJANGO_SUPERUSER_EMAIL": "other@example.com",
                "DJANGO_SUPERUSER_PASSWORD": "Another-test-password-35!",
            },
        ):
            call_command("create_default_tenant", verbosity=0, stdout=StringIO())
        self.assertEqual(Tenant.objects.count(), 1)
        self.assertEqual(tenant.domains.get(is_primary=True).domain, "localhost")
        with schema_context(tenant.schema_name):
            admin.refresh_from_db()
            self.assertEqual(admin.email, "admin@example.com")
            self.assertTrue(admin.check_password("Example-test-password-35!"))
            admin.delete()

        with patch.dict(
            os.environ, {"DJANGO_SUPERUSER_EMAIL": "", "DJANGO_SUPERUSER_PASSWORD": ""}
        ):
            call_command("create_default_tenant", verbosity=0, stdout=StringIO())
        with schema_context(tenant.schema_name):
            self.assertFalse(
                get_user_model().objects.filter(is_superuser=True).exists()
            )

    def test_existing_tenant_is_not_changed(self):
        tenant = Tenant(schema_name="existing", lab_name="Existing")
        tenant.save(verbosity=0)
        Domain.objects.create(tenant=tenant, domain="existing.example.com")

        call_command("create_default_tenant", verbosity=0, stdout=StringIO())

        self.assertEqual(
            list(Tenant.objects.values_list("schema_name", flat=True)), ["existing"]
        )
        self.assertEqual(tenant.domains.get().domain, "existing.example.com")
        with schema_context(tenant.schema_name):
            self.assertFalse(
                get_user_model().objects.filter(is_superuser=True).exists()
            )

    def test_invalid_hostname_does_not_create_tenant(self):
        for hostname in (
            "https://example.com/path",
            "localhost:8000",
            "example.com/path",
        ):
            with (
                self.subTest(hostname=hostname),
                patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": hostname}),
            ):
                with self.assertRaisesMessage(CommandError, "must be a hostname"):
                    call_command(
                        "create_default_tenant", verbosity=0, stdout=StringIO()
                    )

        self.assertFalse(Tenant.objects.exists())
        self.assertFalse(schema_exists("benchbaze"))

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "localhost"})
    def test_invalid_superuser_credentials_do_not_create_tenant(self):
        for email, password in (
            ("", "Example-test-password-35!"),
            ("admin@example.com", ""),
            ("admin@example.com", "   "),
            ("invalid-email", "Example-test-password-35!"),
            ("admin@example.com", "password"),
        ):
            with (
                self.subTest(email=email),
                patch.dict(
                    os.environ,
                    {
                        "DJANGO_SUPERUSER_EMAIL": email,
                        "DJANGO_SUPERUSER_PASSWORD": password,
                    },
                ),
            ):
                with self.assertRaises(CommandError):
                    call_command(
                        "create_default_tenant", verbosity=0, stdout=StringIO()
                    )
                self.assertFalse(Tenant.objects.exists())
                self.assertFalse(schema_exists("benchbaze"))

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "WWW.Example.com"})
    def test_normalizes_configured_domain_for_tenant_routing(self):
        call_command("create_default_tenant", verbosity=0, stdout=StringIO())
        self.assertEqual(Domain.objects.get().domain, "example.com")

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "localhost"})
    def test_refuses_to_reuse_unregistered_schema(self):
        with connection.cursor() as cursor:
            cursor.execute('CREATE SCHEMA "benchbaze"')
        try:
            with self.assertRaisesMessage(
                CommandError, "already exists without a tenant"
            ):
                call_command("create_default_tenant", verbosity=0, stdout=StringIO())
            self.assertFalse(Tenant.objects.exists())
            self.assertTrue(schema_exists("benchbaze"))
        finally:
            with connection.cursor() as cursor:
                cursor.execute('DROP SCHEMA "benchbaze"')

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "localhost"})
    def test_domain_failure_rolls_back_tenant_and_schema(self):
        with patch.object(Domain.objects, "create", side_effect=IntegrityError("test")):
            with self.assertRaises(IntegrityError):
                call_command("create_default_tenant", verbosity=0, stdout=StringIO())

        self.assertFalse(Tenant.objects.exists())
        self.assertFalse(schema_exists("benchbaze"))

    @patch.dict(os.environ, {"DEFAULT_TENANT_DOMAIN": "localhost"})
    def test_superuser_failure_rolls_back_tenant_and_schema(self):
        with patch.object(
            get_user_model().objects,
            "create_superuser",
            side_effect=IntegrityError("test"),
        ):
            with self.assertRaises(IntegrityError):
                call_command("create_default_tenant", verbosity=0, stdout=StringIO())

        self.assertFalse(Tenant.objects.exists())
        self.assertFalse(schema_exists("benchbaze"))
