"""
Tests for object-level and role-based permissions/authorization logic:

- OwnershipFieldsMixin.readonly_fields(): creator / elevated-user / guardian
  object-level permission checks that gate whether a record can be edited
- has_module_permission overrides on various collection admin classes
- CustomGuardedModelAdmin object-permission granting workflow
  (obj_perms_manage_view, obj_perms_manage_user_view, obj_perms_delete)
- Scheduling of the delete_obj_perm_after_24h background task
"""

from unittest.mock import Mock

from background_task.models import Task
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.test import Client, RequestFactory
from django.urls import reverse
from django_tenants.test.cases import FastTenantTestCase
from guardian.shortcuts import assign_perm

from collection.cellline.admin import CellLineDocAdmin
from collection.cellline.models import CellLineDoc
from collection.shared.admin import delete_obj_perm_after_24h
from collection.storage.admin import LocationNameAdmin, StorageAdmin
from collection.storage.models import LocationName, Storage
from collection.wormstrain.models import WormStrain
from common.admin_site import admin_site

User = get_user_model()


def _make_wormstrain(user, name="N2", **kwargs):
    defaults = {"name": name, "organism": "celegans", "created_by": user}
    defaults.update(kwargs)
    return WormStrain.objects.create(**defaults)


# ---------------------------------------------------------------------------
# OwnershipFieldsMixin.readonly_fields()
# ---------------------------------------------------------------------------


class OwnershipReadonlyFieldsTests(FastTenantTestCase):
    """Test the model-level permission logic that decides which fields
    are read-only for a given requesting user"""

    def setUp(self):
        super().setUp()
        self.creator = User.objects.create_user(
            email="creator@example.com", username="creator", password="pass"
        )
        self.strain = _make_wormstrain(self.creator)
        self.factory = RequestFactory()

    def _request_for(self, user):
        request = self.factory.get("/")
        request.user = user
        return request

    def test_creator_can_edit_specific_fields(self):
        """Creator should only have unmodifiable fields as readonly"""
        request = self._request_for(self.creator)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(readonly, self.strain._obj_unmodifiable_fields)

    def test_pi_can_edit_specific_fields(self):
        """A PI (elevated user) should be able to edit specific fields"""
        pi = User.objects.create_user(
            email="pi@example.com", username="pi", password="pass", is_pi=True
        )
        request = self._request_for(pi)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(readonly, self.strain._obj_unmodifiable_fields)

    def test_lab_manager_can_edit_specific_fields(self):
        """A Lab manager (elevated user) should be able to edit specific fields"""
        group = Group.objects.create(name="Lab manager")
        manager = User.objects.create_user(
            email="manager@example.com", username="manager", password="pass"
        )
        manager.groups.add(group)
        request = self._request_for(manager)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(readonly, self.strain._obj_unmodifiable_fields)

    def test_superuser_can_edit_specific_fields(self):
        """A superuser (elevated user) should be able to edit specific fields"""
        superuser = User.objects.create_superuser(
            email="super@example.com", username="super", password="pass"
        )
        request = self._request_for(superuser)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(readonly, self.strain._obj_unmodifiable_fields)

    def test_user_with_object_level_perm_can_edit_specific_fields(self):
        """A regular user granted object-level change permission (via guardian)
        should be able to edit specific fields, even though they are not the
        creator nor an elevated user"""
        grantee = User.objects.create_user(
            email="grantee@example.com", username="grantee", password="pass"
        )
        assign_perm("collection.change_wormstrain", grantee, self.strain)

        request = self._request_for(grantee)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(readonly, self.strain._obj_unmodifiable_fields)

    def test_unrelated_user_cannot_edit_specific_fields(self):
        """A regular user with no relation to the object should have
        both specific and unmodifiable fields marked readonly"""
        other = User.objects.create_user(
            email="other@example.com", username="other", password="pass"
        )
        request = self._request_for(other)
        readonly = self.strain.readonly_fields(request)
        self.assertEqual(
            readonly,
            self.strain._obj_specific_fields + self.strain._obj_unmodifiable_fields,
        )

    def test_object_level_perm_is_object_specific(self):
        """Object-level permission granted for one object should not apply
        to another object of the same model"""
        other_strain = _make_wormstrain(self.creator, name="N3")
        grantee = User.objects.create_user(
            email="grantee2@example.com", username="grantee2", password="pass"
        )
        assign_perm("collection.change_wormstrain", grantee, self.strain)

        request = self._request_for(grantee)
        readonly = other_strain.readonly_fields(request)
        self.assertEqual(
            readonly,
            other_strain._obj_specific_fields + other_strain._obj_unmodifiable_fields,
        )


# ---------------------------------------------------------------------------
# has_module_permission overrides
# ---------------------------------------------------------------------------


class HasModulePermissionTests(FastTenantTestCase):
    """Test admin has_module_permission overrides used to hide/show
    modules on the Django admin index based on user role"""

    def test_storage_admin_visible_to_elevated_user(self):
        """StorageAdmin module should be visible only to elevated users"""
        admin_instance = StorageAdmin(Storage, admin_site)
        request = Mock()
        request.user = Mock(is_elevated_user=True)
        self.assertTrue(admin_instance.has_module_permission(request))

    def test_storage_admin_hidden_from_regular_user(self):
        """StorageAdmin module should be hidden from non-elevated users"""
        admin_instance = StorageAdmin(Storage, admin_site)
        request = Mock()
        request.user = Mock(is_elevated_user=False)
        self.assertFalse(admin_instance.has_module_permission(request))

    def test_cellline_doc_admin_always_hidden(self):
        """CellLineDocAdmin module should always be hidden regardless of role"""
        admin_instance = CellLineDocAdmin(CellLineDoc, admin_site)
        request = Mock()
        request.user = Mock(is_elevated_user=True, is_superuser=True)
        self.assertFalse(admin_instance.has_module_permission(request))

    def test_location_name_admin_always_hidden(self):
        """LocationNameAdmin module should always be hidden regardless of role"""
        admin_instance = LocationNameAdmin(LocationName, admin_site)
        request = Mock()
        request.user = Mock(is_elevated_user=True, is_superuser=True)
        self.assertFalse(admin_instance.has_module_permission(request))


# ---------------------------------------------------------------------------
# CustomGuardedModelAdmin object-permission workflow
# ---------------------------------------------------------------------------


class ObjectPermissionWorkflowTests(FastTenantTestCase):
    """Test the guarded-model-admin object permission granting workflow:
    - who can access the object-permissions management page
    - granting object-level change permission to another user
    - temporary (24h) vs permanent permission grants
    - removing a granted permission
    """

    def setUp(self):
        super().setUp()
        domain = self.tenant.domains.first().domain
        self.client = Client(headers={"host": domain})

        self.regular_lab_member_group = Group.objects.create(name="Regular lab member")

        ct = ContentType.objects.get_for_model(WormStrain)
        self.change_perm = Permission.objects.get(
            codename="change_wormstrain", content_type=ct
        )

        # Creator: has the global change permission (as a regular staff lab
        # member normally would) and owns the object
        self.creator = User.objects.create_user(
            email="creator@example.com",
            username="creator",
            password="pass",
            is_staff=True,
        )
        self.creator.user_permissions.add(self.change_perm)

        # Elevated user (PI): also has the global change permission
        self.pi = User.objects.create_user(
            email="pi@example.com",
            username="pi",
            password="pass",
            is_staff=True,
            is_pi=True,
        )
        self.pi.user_permissions.add(self.change_perm)

        # Unrelated staff user with the global change permission, but who is
        # neither the creator nor an elevated user
        self.unrelated_with_perm = User.objects.create_user(
            email="unrelated@example.com",
            username="unrelated",
            password="pass",
            is_staff=True,
        )
        self.unrelated_with_perm.user_permissions.add(self.change_perm)

        # Staff user without any change permission at all
        self.no_perm_user = User.objects.create_user(
            email="noperm@example.com",
            username="noperm",
            password="pass",
            is_staff=True,
        )

        # Target user to whom permissions get granted. Must belong to
        # "Regular lab member" to appear in the grant form's user choices.
        self.target_user = User.objects.create_user(
            email="target@example.com",
            username="target",
            password="pass",
            is_staff=True,
        )
        self.target_user.groups.add(self.regular_lab_member_group)

        self.strain = _make_wormstrain(self.creator)
        self.url = reverse(
            "admin:collection_wormstrain_permissions", args=[self.strain.pk]
        )

    def _login(self, user):
        """Log in without triggering the OIDC SessionRefresh middleware,
        which would otherwise redirect every request to the OIDC provider
        since force_login()-created sessions have no id_token expiration"""
        self.client.force_login(
            user, backend="common.backends.CaseInsensitiveAuthenticationBackend"
        )

    def test_creator_can_access_permissions_page(self):
        """The creator of the object should be able to access the
        object-permissions management page"""
        self._login(self.creator)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_elevated_user_can_access_permissions_page(self):
        """An elevated user (e.g. PI) should be able to access the
        object-permissions management page even if not the creator"""
        self._login(self.pi)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unrelated_user_with_global_perm_denied(self):
        """A user who has the global change permission but is neither the
        creator nor an elevated user should be denied access"""
        self._login(self.unrelated_with_perm)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_user_without_global_perm_redirected(self):
        """A user without the global change permission should never reach
        the object-permissions page and be redirected to the admin index"""
        self._login(self.no_perm_user)
        response = self.client.get(self.url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("admin:index"))

    def test_creator_can_grant_temporary_permission(self):
        """Creator granting permission without 'is_permanent' should create
        an object-level permission and schedule its removal after 24h"""
        self._login(self.creator)
        initial_task_count = Task.objects.count()

        response = self.client.post(
            self.url,
            {
                "user": self.target_user.email,
                "submit_manage_user": "Grant permission",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            self.target_user.has_perm("collection.change_wormstrain", self.strain)
        )
        # A background task should have been scheduled to remove the permission
        self.assertEqual(Task.objects.count(), initial_task_count + 1)

    def test_creator_can_grant_permanent_permission(self):
        """Granting permission with 'is_permanent' should not schedule a
        removal task"""
        self._login(self.creator)
        initial_task_count = Task.objects.count()

        response = self.client.post(
            self.url,
            {
                "user": self.target_user.email,
                "submit_manage_user": "Grant permission",
                "is_permanent": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            self.target_user.has_perm("collection.change_wormstrain", self.strain)
        )
        # No background task should have been scheduled
        self.assertEqual(Task.objects.count(), initial_task_count)

    def test_obj_perms_manage_user_view_forbidden(self):
        """Managing permissions for a specific user via guardian's default
        view should always be forbidden -- only the custom flow is allowed"""
        self._login(self.creator)
        url = reverse(
            "admin:collection_wormstrain_permissions_manage_user",
            args=[self.strain.pk, self.target_user.pk],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

    def test_obj_perms_delete_removes_permission(self):
        """The custom delete url should remove a previously granted
        object-level permission"""
        assign_perm("collection.change_wormstrain", self.target_user, self.strain)
        self.assertTrue(
            self.target_user.has_perm("collection.change_wormstrain", self.strain)
        )

        self._login(self.creator)
        url = reverse(
            "admin:collection_wormstrain_permissions_delete",
            args=[self.strain.pk, self.target_user.pk],
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        # Permission should be gone; re-fetch user to avoid perm caching
        refreshed_target = User.objects.get(pk=self.target_user.pk)
        self.assertFalse(
            refreshed_target.has_perm("collection.change_wormstrain", self.strain)
        )


# ---------------------------------------------------------------------------
# delete_obj_perm_after_24h background task
# ---------------------------------------------------------------------------


class DeleteObjPermAfter24hTests(FastTenantTestCase):
    """Test the background task used to automatically revoke temporary
    object-level permissions"""

    def setUp(self):
        super().setUp()
        self.creator = User.objects.create_user(
            email="creator2@example.com", username="creator2", password="pass"
        )
        self.grantee = User.objects.create_user(
            email="grantee3@example.com", username="grantee3", password="pass"
        )
        self.strain = _make_wormstrain(self.creator)
        assign_perm("collection.change_wormstrain", self.grantee, self.strain)

    def test_scheduling_creates_task(self):
        """Calling the task normally should schedule it for later execution,
        not run it immediately"""
        initial_count = Task.objects.count()

        delete_obj_perm_after_24h(
            "collection.change_wormstrain",
            self.grantee.id,
            self.strain.id,
            "collection",
            "wormstrain",
        )

        self.assertEqual(Task.objects.count(), initial_count + 1)
        # Permission should still be present, since the task hasn't run yet
        self.assertTrue(
            self.grantee.has_perm("collection.change_wormstrain", self.strain)
        )

    def test_running_task_removes_permission(self):
        """Running the underlying task function should remove the
        object-level permission"""
        delete_obj_perm_after_24h.now(
            "collection.change_wormstrain",
            self.grantee.id,
            self.strain.id,
            "collection",
            "wormstrain",
        )

        refreshed_grantee = User.objects.get(pk=self.grantee.pk)
        self.assertFalse(
            refreshed_grantee.has_perm("collection.change_wormstrain", self.strain)
        )
