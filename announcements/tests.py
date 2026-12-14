from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory
from django.utils import timezone
from django_tenants.test.cases import FastTenantTestCase

from announcements.models import SystemAnnouncement
from common.admin_site import admin_site

User = get_user_model()


class SystemAnnouncementAdminTests(FastTenantTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_superuser(
            email="announcement-admin@example.com",
            password="password",
        )

    def test_index_only_renders_current_announcements_in_newest_first_order(self):
        now = timezone.now()
        visible_older = SystemAnnouncement.objects.create(
            message="Older open-ended announcement",
            starts_at=now - timedelta(days=2),
        )
        visible_newer = SystemAnnouncement.objects.create(
            message="Newer expiring announcement",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(days=1),
        )
        SystemAnnouncement.objects.create(
            message="Expired announcement",
            starts_at=now - timedelta(days=2),
            ends_at=now - timedelta(hours=1),
        )
        SystemAnnouncement.objects.create(
            message="Future announcement",
            starts_at=now + timedelta(hours=1),
        )
        SystemAnnouncement.objects.create(
            message="Inactive announcement",
            starts_at=now - timedelta(hours=1),
            is_active=False,
        )

        request = RequestFactory().get("/")
        request.user = self.user
        request.tenant = self.tenant
        response = admin_site.index(request)
        response.render()

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(visible_older.message, content)
        self.assertIn(visible_newer.message, content)
        self.assertNotIn("Expired announcement", content)
        self.assertNotIn("Future announcement", content)
        self.assertNotIn("Inactive announcement", content)
        self.assertLess(
            content.index(visible_newer.message),
            content.index(visible_older.message),
        )
