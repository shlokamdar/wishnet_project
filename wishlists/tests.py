from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from friendship.models import FriendRequest
from groups.models import Group

from .models import Wishlist, WishlistItem

User = get_user_model()


class WishlistPermissionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('owner', 'owner@example.com', 'pw-Passw0rd!')
        self.stranger = User.objects.create_user('stranger', 'stranger@example.com', 'pw-Passw0rd!')
        self.wishlist = Wishlist.objects.create(user=self.owner, title='Mine', visibility='private')
        self.item = WishlistItem.objects.create(
            wishlist=self.wishlist, name='Book', description='A book',
            price_range='0_100', url='https://example.com/book',
        )

    def login(self, user):
        self.client.force_login(user)

    def test_anonymous_is_sent_to_login(self):
        resp = self.client.get(reverse('wishlists:wishlist_detail', args=[self.wishlist.id]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])

    def test_stranger_cannot_view_private_list(self):
        self.login(self.stranger)
        resp = self.client.get(reverse('wishlists:wishlist_detail', args=[self.wishlist.id]))
        self.assertEqual(resp.status_code, 404)

    def test_stranger_cannot_delete_item(self):
        self.login(self.stranger)
        resp = self.client.post(reverse('wishlists:delete_item', args=[self.item.id]))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(WishlistItem.objects.filter(id=self.item.id).exists())

    def test_stranger_cannot_edit_item_or_list_or_add_items(self):
        self.login(self.stranger)
        data = {'name': 'Hacked', 'description': 'x', 'price_range': '0_100', 'url': 'https://e.com'}
        self.assertEqual(self.client.post(reverse('wishlists:edit_item', args=[self.item.id]), data).status_code, 404)
        self.assertEqual(self.client.post(reverse('wishlists:add_item', args=[self.wishlist.id]), data).status_code, 404)
        self.assertEqual(self.client.get(reverse('wishlists:edit_wishlist', args=[self.wishlist.id])).status_code, 404)
        self.item.refresh_from_db()
        self.assertEqual(self.item.name, 'Book')
        self.assertEqual(self.wishlist.items.count(), 1)

    def test_owner_can_view_and_delete(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse('wishlists:wishlist_detail', args=[self.wishlist.id])).status_code, 200)
        self.client.post(reverse('wishlists:delete_item', args=[self.item.id]))
        self.assertFalse(WishlistItem.objects.filter(id=self.item.id).exists())

    def test_friend_sees_public_list_but_not_private(self):
        FriendRequest.objects.create(from_user=self.owner, to_user=self.stranger, status=FriendRequest.ACCEPTED)
        self.login(self.stranger)
        url = reverse('wishlists:wishlist_detail', args=[self.wishlist.id])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.wishlist.visibility = 'public'
        self.wishlist.save()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_group_member_sees_list_added_to_group(self):
        group = Group.objects.create(name='Office', admin=self.owner, budget_limit=1000)
        group.members.add(self.owner, self.stranger)
        group.wishlists.add(self.wishlist)
        self.login(self.stranger)
        resp = self.client.get(reverse('wishlists:wishlist_detail', args=[self.wishlist.id]))
        self.assertEqual(resp.status_code, 200)

    def test_cannot_attach_wishlist_to_a_group_you_are_not_in(self):
        other_group = Group.objects.create(name='Not mine', admin=self.stranger)
        self.login(self.owner)
        self.client.post(reverse('wishlists:create_wishlist'), {
            'title': 'Sneaky', 'description': '', 'visibility': 'private',
            'group': other_group.id, 'category': 'other',
            'name': 'x', 'price_range': '0_100', 'url': 'https://e.com',
        })
        # The group field is no longer on the form, so the posted group is ignored.
        self.assertFalse(Wishlist.objects.filter(title='Sneaky').exclude(group=None).exists())


class ShareLinkTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('sowner', 'sowner@example.com', 'pw-Passw0rd!')
        self.other = User.objects.create_user('sother', 'sother@example.com', 'pw-Passw0rd!')
        self.wl = Wishlist.objects.create(user=self.owner, title='Birthday')
        WishlistItem.objects.create(wishlist=self.wl, name='Tea set')

    def test_private_by_default_and_share_link_works_without_login(self):
        self.assertFalse(self.wl.is_shared)
        self.client.force_login(self.owner)
        self.client.post(reverse('wishlists:toggle_share', args=[self.wl.pk]))
        self.wl.refresh_from_db()
        self.assertTrue(self.wl.is_shared)
        self.client.logout()
        resp = self.client.get(reverse('wishlists:shared_wishlist', args=[self.wl.share_token]))
        self.assertContains(resp, 'Tea set')

    def test_making_private_kills_old_link(self):
        self.client.force_login(self.owner)
        self.client.post(reverse('wishlists:toggle_share', args=[self.wl.pk]))
        self.wl.refresh_from_db()
        token = self.wl.share_token
        self.client.post(reverse('wishlists:toggle_share', args=[self.wl.pk]))
        self.client.logout()
        self.assertEqual(self.client.get(reverse('wishlists:shared_wishlist', args=[token])).status_code, 404)

    def test_only_owner_can_toggle_and_vault_is_own_lists_only(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('wishlists:toggle_share', args=[self.wl.pk])).status_code, 404)
        resp = self.client.get(reverse('wishlists:vault'))
        self.assertNotContains(resp, 'Birthday')

    def test_text_only_wish_is_enough(self):
        self.client.force_login(self.owner)
        self.client.post(reverse('wishlists:create_wishlist'), {'title': 'Xmas', 'category': 'other', 'name': 'Socks'})
        self.assertTrue(WishlistItem.objects.filter(name='Socks', wishlist__title='Xmas').exists())
