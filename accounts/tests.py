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
