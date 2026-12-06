import secrets
import string

from django.conf import settings
from django.db import models
from django.utils import timezone


JOIN_CODE_ALPHABET = string.ascii_uppercase + string.digits


def generate_group_code():
    return ''.join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(8))


class Group(models.Model):
    name = models.CharField(max_length=255)
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='admin_groups',
    )  # The user who manages the group

    budget_limit = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    group_members_limit = models.IntegerField(default=10)

    # Members can join until this moment; the admin draws names after it.
    registration_deadline = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    # Set when the admin draws names; membership is frozen from then on.
    drawn_at = models.DateTimeField(null=True, blank=True)
    # Set when the admin reveals who everyone's Santa was.
    revealed_at = models.DateTimeField(null=True, blank=True)

    # Join code for group invitations (older groups have 6 characters)
    join_code = models.CharField(max_length=8, unique=True, blank=True, editable=False)

    members = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='group_members')

    # Wishlists members have added to the group
    wishlists = models.ManyToManyField('wishlists.Wishlist', related_name='groups', blank=True)

    @property
    def names_drawn(self):
        return self.drawn_at is not None

    @property
    def registration_open(self):
        if self.names_drawn:
            return False
        return self.registration_deadline is None or timezone.now() < self.registration_deadline

    @property
    def revealed(self):
        return self.revealed_at is not None

    def save(self, *args, **kwargs):
        """Generate a unique join code on first save."""
        if not self.join_code:
            while True:
                code = generate_group_code()
                if not Group.objects.filter(join_code=code).exists():
                    self.join_code = code
                    break
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Assignment(models.Model):
    """In `group`, `giver` buys a gift for `receiver`. One row per giver per group."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='assignments')
    giver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='santa_assignments',
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='giftee_assignments',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    gift_sent = models.BooleanField(default=False)
    gift_received = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['group', 'giver'], name='one_giftee_per_giver_per_group'),
            models.UniqueConstraint(fields=['group', 'receiver'], name='one_santa_per_receiver_per_group'),
            models.CheckConstraint(condition=~models.Q(giver=models.F('receiver')), name='no_self_assignment'),
        ]

    def __str__(self):
        return f'{self.group}: assignment #{self.pk}'


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    pseudoname = models.CharField(max_length=100, blank=True, null=True)

    def __str__(self):
        return self.user.username


class Membership(models.Model):
    """A member's gift preferences for one group."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='entries')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='group_entries')
    preferences = models.TextField(
        blank=True,
        help_text="Likes, dislikes, sizes, allergies — anything that helps your Santa.",
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user'], name='one_entry_per_member')]


class Wish(models.Model):
    """One item on a member's wishlist for a group: plain text, with an optional link and price."""

    entry = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name='wishes')
    text = models.CharField(max_length=200)
    link = models.URLField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class Exclusion(models.Model):
    """Two members who must not draw each other (in either direction)."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='exclusions')
    user_a = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    user_b = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['group', 'user_a', 'user_b'], name='unique_exclusion'),
            models.CheckConstraint(condition=~models.Q(user_a=models.F('user_b')), name='exclusion_needs_two_people'),
        ]


class Message(models.Model):
    """Anonymous chat between a Santa (giver) and their giftee, tied to one assignment."""

    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='messages')
    from_santa = models.BooleanField()
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']
