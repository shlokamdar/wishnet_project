"""The Secret Santa draw."""
import random

from django.db import transaction
from django.utils import timezone

from .models import Assignment, Exclusion, Group

# With 2 people each one knows who their Santa is, so 3 is the minimum.
MIN_MEMBERS_TO_DRAW = 3

_rng = random.SystemRandom()
MAX_SHUFFLES = 2000


def _excluded_pairs(group):
    pairs = set()
    for a, b in Exclusion.objects.filter(group=group).values_list('user_a_id', 'user_b_id'):
        pairs.add((a, b))
        pairs.add((b, a))
    return pairs


def _shuffle_into_loop(members, excluded):
    """Shuffle until no giver→receiver link in the loop is an excluded pair."""
    for _ in range(MAX_SHUFFLES):
        _rng.shuffle(members)
        if not any((members[i].id, members[(i + 1) % len(members)].id) in excluded
                   for i in range(len(members))):
            return members
    raise DrawError("Couldn't find a draw that respects all the 'don't pair' rules. Remove one and try again.")


class DrawError(Exception):
    """The draw can't run; the message is safe to show the admin."""


def draw_names(group, *, redraw=False):
    """Assign every member of `group` one giftee.

    Members are shuffled into a single loop (A→B→C→…→A), so nobody draws
    themselves and everyone gives and receives exactly once. A finished draw
    is only replaced when `redraw` is True.
    """
    with transaction.atomic():
        # Lock the group row so two clicks can't run two draws at once.
        group = Group.objects.select_for_update().get(pk=group.pk)

        if group.names_drawn and not redraw:
            raise DrawError("Names have already been drawn for this group.")

        members = list(group.members.all())
        if len(members) < MIN_MEMBERS_TO_DRAW:
            raise DrawError(
                f"You need at least {MIN_MEMBERS_TO_DRAW} members to draw names "
                f"(this group has {len(members)})."
            )

        members = _shuffle_into_loop(members, _excluded_pairs(group))
        group.assignments.all().delete()
        assignments = Assignment.objects.bulk_create([
            Assignment(group=group, giver=giver, receiver=members[(i + 1) % len(members)])
            for i, giver in enumerate(members)
        ])

        group.drawn_at = timezone.now()
        group.revealed_at = None
        group.save(update_fields=['drawn_at', 'revealed_at', 'updated_at'])
    return assignments


def giftee_for(group, user):
    """The member `user` buys for in `group`, or None before the draw."""
    assignment = (
        Assignment.objects.filter(group=group, giver=user).select_related('receiver').first()
    )
    return assignment.receiver if assignment else None


def santa_assignment_for(group, user):
    """The assignment where `user` is the receiver. Use only for the chat, never to show a name."""
    return Assignment.objects.filter(group=group, receiver=user).first()


def members_without_wishes(group):
    from .models import Wish
    with_wishes = Wish.objects.filter(entry__group=group).values('entry__user_id')
    return group.members.exclude(id__in=with_wishes)
