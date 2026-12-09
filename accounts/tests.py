from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class ProfileAccessTests(TestCase):
    def test_view_profile_requires_login(self):
        user = User.objects.create_user('a', 'a@example.com', 'pw-Passw0rd!')
        resp = self.client.get(reverse('accounts:view_profile', args=[user.id]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])


class SignupFoodTests(TestCase):
    def test_signup_asks_for_food_preference(self):
        url = reverse('accounts:register')
        data = {'first_name': 'Zoe', 'email': 'zoe@example.com',
                'password1': 'pw-Passw0rd!x', 'password2': 'pw-Passw0rd!x'}
        resp = self.client.post(url, data)
        self.assertFalse(User.objects.filter(email='zoe@example.com').exists(), "food preference is required")
        self.client.post(url, {**data, 'food_preference': 'jain', 'food_notes': 'no soy'})
        zoe = User.objects.get(email='zoe@example.com')
        self.assertEqual((zoe.food_preference, zoe.food_notes), ('jain', 'no soy'))


class PasswordLinkTests(TestCase):
    def test_link_sets_password_once(self):
        from io import StringIO
        from django.core.management import call_command
        owner = User.objects.create_superuser('o@example.com', 'o@example.com', None)
        out = StringIO()
        call_command('password_link', 'o@example.com', stdout=out)
        path = '/' + out.getvalue().strip().split('/', 3)[3]
        page = self.client.get(path, follow=True)
        self.assertContains(page, 'Choose your password')
        resp = self.client.post(page.redirect_chain[-1][0], {'new_password1': 'Fresh-Passw0rd!9', 'new_password2': 'Fresh-Passw0rd!9'})
        self.assertRedirects(resp, reverse('accounts:set_password_done'))
        owner.refresh_from_db()
        self.assertTrue(owner.check_password('Fresh-Passw0rd!9'))
        self.assertContains(self.client.get(path, follow=True), 'This link has expired')


class ChangePasswordAndOwnerLinkTests(TestCase):
    def test_change_password_needs_old_one(self):
        u = User.objects.create_user('a@example.com', 'a@example.com', 'Old-Passw0rd!1')
        self.client.force_login(u)
        url = reverse('accounts:change_password')
        self.client.post(url, {'old_password': 'wrong', 'new_password1': 'New-Passw0rd!2', 'new_password2': 'New-Passw0rd!2'})
        u.refresh_from_db()
        self.assertTrue(u.check_password('Old-Passw0rd!1'))
        self.client.post(url, {'old_password': 'Old-Passw0rd!1', 'new_password1': 'New-Passw0rd!2', 'new_password2': 'New-Passw0rd!2'})
        u.refresh_from_db()
        self.assertTrue(u.check_password('New-Passw0rd!2'))

    def test_only_owner_can_make_reset_links(self):
        friend = User.objects.create_user('f@example.com', 'f@example.com', 'pw-Passw0rd!')
        url = reverse('groups:owner_reset_link', args=[friend.id])
        self.client.force_login(friend)
        self.assertEqual(self.client.post(url).status_code, 404)
        owner = User.objects.create_superuser('o@example.com', 'o@example.com', 'pw-Passw0rd!')
        self.client.force_login(owner)
        resp = self.client.post(url)
        self.assertContains(resp, '/accounts/set-password/')
        link = resp.context['link']
        self.client.logout()
        page = self.client.get(link, follow=True)
        self.assertContains(page, 'Choose your password')
