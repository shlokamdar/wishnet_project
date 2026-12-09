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
