from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def password_link_path(user):
    """Path of a one-time "choose your password" page (works once, expires after 3 days)."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return reverse('accounts:set_password', args=[uid, default_token_generator.make_token(user)])
