import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.http.request import split_domain_port
from django_tenants.utils import (
    get_public_schema_name,
    remove_www,
    schema_context,
    schema_exists,
    tenant_context,
)

from tenants.models import Domain, Tenant


class Command(BaseCommand):
    help = "Create the initial BenchBaze tenant if no tenants exist."

    def handle(self, *args, **options):
        with schema_context(get_public_schema_name()), transaction.atomic():
            with connection.cursor() as cursor:
                table = connection.ops.quote_name(Tenant._meta.db_table)
                cursor.execute(f"LOCK TABLE {table} IN EXCLUSIVE MODE")

            if Tenant.objects.exists():
                self.stdout.write("Existing tenant found; skipping default tenant.")
                return

            hostname = (
                os.environ.get("DEFAULT_TENANT_DOMAIN", "localhost").strip().lower()
            )
            domain, port = split_domain_port(hostname)
            if not domain or port or domain != hostname or ":" in domain:
                raise CommandError(
                    "DEFAULT_TENANT_DOMAIN must be a hostname without a scheme, port, or path."
                )
            domain = remove_www(domain)
            if not domain:
                raise CommandError("DEFAULT_TENANT_DOMAIN must not be empty.")

            schema_name = "benchbaze"
            if schema_exists(schema_name):
                raise CommandError(
                    f"Schema '{schema_name}' already exists without a tenant; "
                    "refusing to reuse it."
                )

            email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
            password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
            if not email or not password.strip():
                raise CommandError(
                    "Set DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD "
                    "to create the default tenant."
                )
            user_model = get_user_model()
            try:
                email = user_model._meta.get_field("email").clean(email, None)
                validate_password(password, user=user_model(email=email))
            except ValidationError as exc:
                raise CommandError(
                    "Invalid default superuser credentials: " + "; ".join(exc.messages)
                ) from exc

            tenant = Tenant(schema_name=schema_name, lab_name="BenchBaze")
            tenant.save(verbosity=options["verbosity"])
            Domain.objects.create(tenant=tenant, domain=domain, is_primary=True)
            with tenant_context(tenant):
                user_model.objects.create_superuser(email=email, password=password)
            self.stdout.write(f"Created default tenant '{schema_name}' for '{domain}'.")
            self.stdout.write("Created default tenant superuser.")
