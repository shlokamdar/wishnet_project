from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts.password_links import password_link_path


class Command(BaseCommand):
    help = "Print a one-time link where a user can choose a new password (valid for 3 days, works once)."

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, email, **options):
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"No account with email {email}")
        path = password_link_path(user)
        host = next((h for h in settings.ALLOWED_HOSTS if h not in ('localhost', '127.0.0.1')), '127.0.0.1:8000')
        scheme = 'http' if host.startswith('127.') else 'https'
        self.stdout.write(f"{scheme}://{host}{path}")
