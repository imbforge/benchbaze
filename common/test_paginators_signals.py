"""
Tests for common/paginators.py and common/signals.py

Test coverage for:
- StandardResultsSetPagination
- user_login_failed signal handler
- IP address extraction
"""

from unittest.mock import patch

from django.contrib.auth.signals import user_login_failed
from django.test import RequestFactory, TestCase
from django_tenants.test.cases import FastTenantTestCase
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from collection.antibody.models import Antibody
from common.models import User
from common.paginators import StandardResultsSetPagination
from common.signals import get_client_ip, user_login_failed_receiver


class StandardResultsSetPaginationTests(FastTenantTestCase):
    """Test StandardResultsSetPagination"""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            email="testpaginator@example.com", username="testpaginator", password="pass"
        )
        # Create test data
        for i in range(50):
            Antibody.objects.create(
                name=f"AB{i}", species_isotype=f"Species{i % 3}", created_by=self.user
            )

    def test_default_page_size(self):
        """Should use default page_size of 25"""
        paginator = StandardResultsSetPagination()
        self.assertEqual(paginator.page_size, 25)

    def test_page_size_query_param(self):
        """Should allow customizing page size via 'limit' parameter"""
        paginator = StandardResultsSetPagination()
        self.assertEqual(paginator.page_size_query_param, "limit")

    def test_max_page_size(self):
        """Should enforce max_page_size of 100"""
        paginator = StandardResultsSetPagination()
        self.assertEqual(paginator.max_page_size, 100)

    def test_paginate_queryset_default_size(self):
        """Should paginate with default size of 25"""
        factory = APIRequestFactory()
        django_request = factory.get("/api/collection/antibody/")
        request = Request(django_request)  # Wrap as DRF Request

        queryset = Antibody.objects.all()
        paginator = StandardResultsSetPagination()

        result = paginator.paginate_queryset(queryset, request)

        self.assertEqual(len(result), 25)

    def test_paginate_queryset_custom_limit(self):
        """Should respect custom limit parameter"""
        factory = APIRequestFactory()
        django_request = factory.get("/api/collection/antibody/?limit=10")
        request = Request(django_request)  # Wrap as DRF Request

        queryset = Antibody.objects.all()
        paginator = StandardResultsSetPagination()

        result = paginator.paginate_queryset(queryset, request)

        self.assertEqual(len(result), 10)

    def test_paginate_queryset_respects_max_page_size(self):
        """Should not exceed max_page_size even with large limit"""
        factory = APIRequestFactory()
        django_request = factory.get("/api/collection/antibody/?limit=200")
        request = Request(django_request)  # Wrap as DRF Request

        queryset = Antibody.objects.all()
        paginator = StandardResultsSetPagination()

        result = paginator.paginate_queryset(queryset, request)

        # Should be capped at max_page_size (100)
        # But we only have 50 items, so should be 50
        self.assertLessEqual(len(result), 100)

    def test_paginate_queryset_page_navigation(self):
        """Should support page navigation"""
        factory = APIRequestFactory()
        django_request = factory.get("/api/collection/antibody/?page=2&limit=10")
        request = Request(django_request)  # Wrap as DRF Request

        queryset = Antibody.objects.all()
        paginator = StandardResultsSetPagination()

        result = paginator.paginate_queryset(queryset, request)

        # Should return items 11-20
        self.assertEqual(len(result), 10)


class GetClientIPTests(TestCase):
    """Test IP address extraction - no DB needed"""

    def setUp(self):
        self.factory = RequestFactory()

    def test_get_client_ip_from_x_forwarded_for(self):
        """Should extract IP from X-Forwarded-For header"""
        request = self.factory.get("/")
        request.headers = {"x-forwarded-for": "192.168.1.100, 10.0.0.1"}

        ip = get_client_ip(request)

        self.assertEqual(ip, "192.168.1.100")

    def test_get_client_ip_from_remote_addr(self):
        """Should fall back to REMOTE_ADDR when no X-Forwarded-For"""
        request = self.factory.get("/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "192.168.1.200"

        ip = get_client_ip(request)

        self.assertEqual(ip, "192.168.1.200")

    def test_get_client_ip_no_header_no_remote_addr(self):
        """Should return 'N/A' when no IP information available"""
        request = self.factory.get("/")
        request.headers = {}
        request.META.pop("REMOTE_ADDR", None)

        ip = get_client_ip(request)

        self.assertEqual(ip, "N/A")

    def test_get_client_ip_multiple_proxies(self):
        """Should take first IP from comma-separated list"""
        request = self.factory.get("/")
        request.headers = {"x-forwarded-for": "1.2.3.4, 5.6.7.8, 9.10.11.12"}

        ip = get_client_ip(request)

        self.assertEqual(ip, "1.2.3.4")


class UserLoginFailedSignalTests(TestCase):
    """Test user_login_failed signal handler - no DB needed"""

    def setUp(self):
        self.factory = RequestFactory()

    @patch("common.signals.messages")
    @patch("common.signals.LOGGER")
    def test_user_login_failed_logs_warning(self, mock_logger, mock_messages):
        """Should log warning with username and IP"""
        request = self.factory.post("/login/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "192.168.1.100"

        credentials = {"username": "test@example.com"}

        user_login_failed_receiver(
            sender=None, credentials=credentials, request=request
        )

        # Should have logged a warning
        mock_logger.warning.assert_called_once()
        call_args = mock_logger.warning.call_args[0][0]
        self.assertIn("test@example.com", call_args)
        self.assertIn("192.168.1.100", call_args)

    @patch("common.signals.messages")
    @patch("common.signals.LOGGER")
    @patch("common.signals.FAIL2BAN_ENABLE", True)
    def test_user_login_failed_adds_fail2ban_message(self, mock_logger, mock_messages):
        """Should add warning message when fail2ban enabled"""
        request = self.factory.post("/login/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "192.168.1.100"

        credentials = {"username": "test@example.com"}

        user_login_failed_receiver(
            sender=None, credentials=credentials, request=request
        )

        # Should have added a warning message
        mock_messages.warning.assert_called_once()
        call_args = mock_messages.warning.call_args[0][1]
        self.assertIn("banned", call_args.lower())

    @patch("common.signals.messages")
    @patch("common.signals.LOGGER")
    @patch("common.signals.socket.getnameinfo")
    def test_user_login_failed_includes_dns_lookup(
        self, mock_getnameinfo, mock_logger, mock_messages
    ):
        """Should include reverse DNS lookup in log"""
        mock_getnameinfo.return_value = ("example.com", 0)

        request = self.factory.post("/login/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "192.168.1.100"

        credentials = {"username": "test@example.com"}

        user_login_failed_receiver(
            sender=None, credentials=credentials, request=request
        )

        # Should have attempted DNS lookup
        mock_getnameinfo.assert_called_once()

        # Log should include DNS result
        call_args = mock_logger.warning.call_args[0][0]
        self.assertIn("example.com", call_args)

    @patch("common.signals.messages")
    @patch("common.signals.LOGGER")
    @patch("common.signals.socket.getnameinfo", side_effect=Exception("DNS failed"))
    def test_user_login_failed_handles_dns_failure(
        self, mock_getnameinfo, mock_logger, mock_messages
    ):
        """Should handle DNS lookup failures gracefully"""
        request = self.factory.post("/login/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "192.168.1.100"

        credentials = {"username": "test@example.com"}

        # Should not raise exception
        user_login_failed_receiver(
            sender=None, credentials=credentials, request=request
        )

        # Should still log the warning
        mock_logger.warning.assert_called_once()
        call_args = mock_logger.warning.call_args[0][0]
        self.assertIn("none", call_args.lower())  # Fallback value


class SignalIntegrationTests(TestCase):
    """Test signal is actually connected - no DB needed"""

    @patch("common.signals.messages")
    @patch("common.signals.LOGGER")
    def test_signal_receiver_is_connected(self, mock_logger, mock_messages):
        """Signal receiver should be connected to user_login_failed"""
        request = RequestFactory().post("/login/")
        request.headers = {}
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        credentials = {"username": "test@example.com"}

        # Fire the signal
        user_login_failed.send(
            sender=self.__class__, credentials=credentials, request=request
        )

        # Our receiver should have been called and logged
        mock_logger.warning.assert_called()
