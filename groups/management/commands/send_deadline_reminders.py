"""Email members who haven't added wishes when a group's sign-up deadline is under 24 hours away.

Run it every hour, e.g. with Windows Task Scheduler or cron:
    python manage.py send_deadline_reminders
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from groups.emails import send_reminder_emails
from groups.models import Group
from groups.services import members_without_wishes


class Command(BaseCommand):
    help = "Send 24-hour deadline reminders to members with no wishes."

    def handle(self, *args, **options):
        now = timezone.now()
        groups = Group.objects.filter(
            drawn_at__isnull=True, reminder_sent_at__isnull=True,
            registration_deadline__gt=now, registration_deadline__lte=now + timedelta(hours=24),
        )
        total = 0
        for group in groups:
            users = members_without_wishes(group)
            total += send_reminder_emails(group, users)
            group.reminder_sent_at = now
            group.save(update_fields=['reminder_sent_at'])
        self.stdout.write(f"Sent {total} reminder(s) for {len(groups)} group(s).")
