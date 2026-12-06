from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wishlists.models import Wishlist

from .models import Group

User = get_user_model()


class GroupPermissionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin', 'admin@example.com', 'pw-Passw0rd!')
        self.member = User.objects.create_user('member', 'member@example.com', 'pw-Passw0rd!')
        self.outsider = User.objects.create_user('outsider', 'out@example.com', 'pw-Passw0rd!')
        self.group = Group.objects.create(name='Office', admin=self.admin, budget_limit=1000)
        self.group.members.add(self.admin, self.member)

    def test_outsider_cannot_open_group_or_see_join_code(self):
        self.client.force_login(self.outsider)
        resp = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertEqual(resp.status_code, 404)

    def test_member_can_open_group(self):
        self.client.force_login(self.member)
        resp = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertEqual(resp.status_code, 200)

    def test_non_admin_cannot_remove_members(self):
        self.client.force_login(self.member)
        resp = self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.admin.id})
        self.assertEqual(resp.status_code, 404)
        self.assertIn(self.admin, self.group.members.all())

    def test_admin_cannot_remove_themselves(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.admin.id})
        self.assertIn(self.admin, self.group.members.all())

    def test_admin_can_remove_member(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.member.id})
        self.assertNotIn(self.member, self.group.members.all())

    def test_cannot_add_someone_elses_wishlist_to_group(self):
        theirs = Wishlist.objects.create(user=self.admin, title='Admin list')
        self.client.force_login(self.member)
        resp = self.client.post(reverse('groups:add_wishlist_to_group', args=[self.group.id]), {'wishlist': theirs.id})
        self.assertEqual(resp.status_code, 404)
        self.assertNotIn(theirs, self.group.wishlists.all())

    def test_draw_requires_post(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('groups:assign_secret_santa', args=[self.group.id]))
        self.assertEqual(resp.status_code, 405)
