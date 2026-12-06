"""Emails WishNet sends. Each email has an HTML template and a plain-text fallback."""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import strip_tags


def _absolute(request, path):
    return request.build_absolute_uri(path) if request else f"{settings.SITE_URL.rstrip('/')}{path}"


def _build(subject, template, context, to):
    html = render_to_string(f'emails/{template}.html', context)
    msg = EmailMultiAlternatives(subject, strip_tags(html), settings.DEFAULT_FROM_EMAIL, [to])
    msg.attach_alternative(html, 'text/html')
    return msg


def _send_all(messages):
    """Send in one SMTP connection. Returns how many were sent."""
    messages = [m for m in messages if m.to and m.to[0]]
    if not messages:
        return 0
    with get_connection() as connection:
        return connection.send_messages(messages) or 0


def send_assignment_emails(group, request=None):
    group_url = _absolute(request, reverse('groups:group_detail', args=[group.id]))
    return _send_all([
        _build(
            f"Your Secret Santa giftee in {group.name}",
            'assignment',
            {'group': group, 'giver': a.giver, 'receiver': a.receiver, 'group_url': group_url},
            a.giver.email,
        )
        for a in group.assignments.select_related('giver', 'receiver')
    ])


def send_welcome_email(group, user, request=None):
    group_url = _absolute(request, reverse('groups:group_detail', args=[group.id]))
    return _send_all([_build(
        f"You're in {group.name} on WishNet",
        'welcome',
        {'group': group, 'user': user, 'group_url': group_url},
        user.email,
    )])


def send_reminder_emails(group, users, request=None):
    group_url = _absolute(request, reverse('groups:group_detail', args=[group.id]))
    return _send_all([
        _build(
            f"⏰ Add your wishes to {group.name}",
            'reminder',
            {'group': group, 'user': user, 'group_url': group_url},
            user.email,
        )
        for user in users
    ])
