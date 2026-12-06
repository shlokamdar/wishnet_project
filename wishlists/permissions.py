from django.db.models import Q
from django.http import Http404

from friendship.models import FriendRequest
from groups.models import Group


def are_friends(user_a, user_b):
    return FriendRequest.objects.filter(
        Q(from_user=user_a, to_user=user_b) | Q(from_user=user_b, to_user=user_a),
        status=FriendRequest.ACCEPTED,
    ).exists()


def shares_group_with_wishlist(user, wishlist):
    """True if the wishlist is attached to a group the user belongs to."""
    return Group.objects.filter(
        Q(wishlists=wishlist) | Q(wishlist_set=wishlist),
        members=user,
    ).exists()


def can_view_wishlist(user, wishlist):
    if not user.is_authenticated:
        return False
    if wishlist.user_id == user.id:
        return True
    if wishlist.visibility == 'public' and are_friends(user, wishlist.user):
        return True
    return shares_group_with_wishlist(user, wishlist)


def get_viewable_wishlist_or_404(user, **lookup):
    from .models import Wishlist

    try:
        wishlist = Wishlist.objects.get(**lookup)
    except Wishlist.DoesNotExist:
        raise Http404
    if not can_view_wishlist(user, wishlist):
        # 404 rather than 403 so IDs of other people's lists aren't confirmed.
        raise Http404
    return wishlist
