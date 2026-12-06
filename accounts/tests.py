import re
import time

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts import views

User = get_user_model()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTests(TestCase):
    def setUp(self):
        self.victim = User.objects.create_user('victim', 'victim@example.com', 'OldPassw0rd!x')

    def _request_code(self, email='victim@example.com'):
        return self.client.post(reverse('accounts:forgot_password'), {'email': email})

    def _code_from_email(self):
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)

    def test_reset_page_without_verified_code_redirects(self):
        resp = self.client.get(reverse('accounts:reset_password'))
        self.assertRedirects(resp, reverse('accounts:forgot_password'))

    def test_cannot_reset_by_posting_directly(self):
        self.client.post(reverse('accounts:reset_password'), {
            'new_password1': 'Hacked-Passw0rd!', 'new_password2': 'Hacked-Passw0rd!',
        })
        self.victim.refresh_from_db()
        self.assertTrue(self.victim.check_password('OldPassw0rd!x'))

    def test_full_flow_resets_password(self):
        self._request_code()
        self.assertEqual(len(mail.outbox), 1)
        resp = self.client.post(reverse('accounts:verify_otp'), {'otp': self._code_from_email()})
        self.assertRedirects(resp, reverse('accounts:reset_password'))
        resp = self.client.post(reverse('accounts:reset_password'), {
            'new_password1': 'Brand-new-Passw0rd', 'new_password2': 'Brand-new-Passw0rd',
        })
        self.assertRedirects(resp, reverse('accounts:login'))
        self.victim.refresh_from_db()
        self.assertTrue(self.victim.check_password('Brand-new-Passw0rd'))
        # The session can't be reused for a second reset.
        resp = self.client.get(reverse('accounts:reset_password'))
        self.assertRedirects(resp, reverse('accounts:forgot_password'))

    def test_unknown_email_gets_same_response_and_no_mail(self):
        resp = self._request_code('nobody@example.com')
        self.assertRedirects(resp, reverse('accounts:verify_otp'))
        self.assertEqual(len(mail.outbox), 0)

    def test_wrong_code_does_not_verify(self):
        self._request_code()
        code = self._code_from_email()
        wrong = '000000' if code != '000000' else '111111'
        self.client.post(reverse('accounts:verify_otp'), {'otp': wrong})
        resp = self.client.get(reverse('accounts:reset_password'))
        self.assertRedirects(resp, reverse('accounts:forgot_password'))

    def test_code_locks_after_max_attempts(self):
        self._request_code()
        code = self._code_from_email()
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(views.OTP_MAX_ATTEMPTS):
            self.client.post(reverse('accounts:verify_otp'), {'otp': wrong})
        resp = self.client.post(reverse('accounts:verify_otp'), {'otp': code})
        self.assertRedirects(resp, reverse('accounts:forgot_password'))

    def test_code_expires(self):
        self._request_code()
        code = self._code_from_email()
        session = self.client.session
        session['reset_otp_created'] = time.time() - views.OTP_TTL_SECONDS - 1
        session.save()
        resp = self.client.post(reverse('accounts:verify_otp'), {'otp': code})
        self.assertRedirects(resp, reverse('accounts:forgot_password'))


class ProfileAccessTests(TestCase):
    def test_view_profile_requires_login(self):
        user = User.objects.create_user('a', 'a@example.com', 'pw-Passw0rd!')
        resp = self.client.get(reverse('accounts:view_profile', args=[user.id]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])
