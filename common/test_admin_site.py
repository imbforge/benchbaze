from django.test import RequestFactory, SimpleTestCase

from .admin_site import admin_site


class ProtectedNonDjangoViewTests(SimpleTestCase):
    def test_viewer_root_is_served_as_html(self):
        response = admin_site.protect_non_django_view(
            RequestFactory().get("/ove/"), root_path="ove", url_path=""
        )

        self.assertEqual(response["Content-Type"], "text/html")
        self.assertEqual(response["X-Accel-Redirect"], "/ove_secret/")

    def test_viewer_asset_preserves_its_content_type(self):
        response = admin_site.protect_non_django_view(
            RequestFactory().get("/ove/assets/viewer.js"),
            root_path="ove",
            url_path="assets/viewer.js",
        )

        self.assertIn(
            response["Content-Type"], ("application/javascript", "text/javascript")
        )
        self.assertEqual(response["X-Accel-Redirect"], "/ove_secret/assets/viewer.js")
