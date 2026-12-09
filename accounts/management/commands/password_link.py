from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


class Command(BaseCommand):
    help = "Print a one-time link where a user can choose a new password (valid for 3 days, works once)."

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, email, **options):
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"No account with email {email}")
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        path = reverse('accounts:set_password', args=[uid, default_token_generator.make_token(user)])
        host = next((h for h in settings.ALLOWED_HOSTS if h not in ('localhost', '127.0.0.1')), '127.0.0.1:8000')
        scheme = 'http' if host.startswith('127.') else 'https'
        self.stdout.write(f"{scheme}://{host}{path}")
