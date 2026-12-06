import secrets

from django.contrib import messages
from django.views.decorators.http import require_POST
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from groups.models import Group

from .forms import WishlistForm, WishlistItemForm
from .models import Wishlist, WishlistItem
from .permissions import are_friends, get_viewable_wishlist_or_404


@login_required
def create_wishlist(request):
    if request.method == 'POST':
        wishlist_form = WishlistForm(request.POST, user=request.user)
        item_form = WishlistItemForm(request.POST, request.FILES)

        if wishlist_form.is_valid() and item_form.is_valid():
            wishlist = wishlist_form.save(commit=False)
            wishlist.user = request.user
            wishlist.save()

            item = item_form.save(commit=False)
            item.wishlist = wishlist
            item.save()

            messages.success(request, f"'{wishlist.title}' is in your vault. It's private until you share it.")
            return redirect('wishlists:wishlist_detail', pk=wishlist.pk)
    else:
        wishlist_form = WishlistForm(user=request.user)
        item_form = WishlistItemForm()

    return render(request, 'wishlists/create.html', {
        'wishlist_form': wishlist_form,
        'item_form': item_form,
        'groups': Group.objects.filter(members=request.user),
    })


@login_required
def vault(request):
    """Your own wishlists. Private by default; each can get a secret share link."""
    wishlists = Wishlist.objects.filter(user=request.user).prefetch_related('items').order_by('-created_at')
    return render(request, 'wishlists/vault.html', {
        'wishlists': wishlists,
        'share_base': request.build_absolute_uri('/wishlists/s/'),
    })


@login_required
@require_POST
def toggle_share(request, pk):
    wishlist = get_object_or_404(Wishlist, pk=pk, user=request.user)
    if wishlist.share_token:
        wishlist.share_token = None
        messages.success(request, f"'{wishlist.title}' is private again. The old link no longer works.")
    else:
        wishlist.share_token = secrets.token_urlsafe(16)
        messages.success(request, f"Share link created for '{wishlist.title}'. Only people with the link can see it.")
    wishlist.save(update_fields=['share_token'])
    return redirect(request.POST.get('next') or 'wishlists:vault')


def shared_wishlist(request, token):
    """Read-only view for anyone holding the secret link. No login needed."""
    wishlist = get_object_or_404(Wishlist.objects.select_related('user'), share_token=token)
    return render(request, 'wishlists/shared.html', {'wishlist': wishlist, 'items': wishlist.items.all()})


@login_required
def wishlist_list(request, user_id):
    if int(user_id) == request.user.id:
        return redirect('wishlists:vault')
    owner = get_object_or_404(get_user_model(), id=user_id)
    wishlists = Wishlist.objects.filter(user=owner)
    is_own_wishlists = request.user.id == owner.id

    if not is_own_wishlists:
        # Public lists are for friends only ("Public (My Friends)").
        if are_friends(request.user, owner):
            wishlists = wishlists.filter(visibility='public')
        else:
            wishlists = wishlists.none()

    return render(request, 'wishlists/wishlist_list.html', {
        'wishlists': wishlists,
        'user': owner,
        'is_own_wishlists': is_own_wishlists,
    })


@login_required
def wishlist_detail(request, pk):
    wishlist = get_viewable_wishlist_or_404(request.user, pk=pk)
    share_url = request.build_absolute_uri(reverse('wishlists:share_wishlist', args=[wishlist.id]))
    return render(request, 'wishlists/wishlist_detail.html', {
        'wishlist': wishlist,
        'items': wishlist.items.all(),
        'share_url': share_url,
        'user': request.user,
    })


@login_required
def edit_wishlist(request, pk):
    wishlist = get_object_or_404(Wishlist, pk=pk, user=request.user)
    wishlist_item = wishlist.items.first()

    if request.method == 'POST':
        wishlist_form = WishlistForm(request.POST, instance=wishlist, user=request.user)
        item_form = WishlistItemForm(request.POST, request.FILES, instance=wishlist_item)

        if wishlist_form.is_valid() and item_form.is_valid():
            wishlist_form.save()

            item = item_form.save(commit=False)
            item.wishlist = wishlist
            item.save()

            messages.success(request, "Wishlist and item updated successfully!")
            return redirect('wishlists:wishlist_detail', pk=wishlist.pk)
    else:
        wishlist_form = WishlistForm(instance=wishlist, user=request.user)
        item_form = WishlistItemForm(instance=wishlist_item)

    return render(request, 'wishlists/edit_wishlist.html', {
        'wishlist_form': wishlist_form,
        'item_form': item_form,
        'wishlist': wishlist,
        'existing_item': wishlist_item,
    })


@login_required
def add_item(request, wishlist_id):
    wishlist = get_object_or_404(Wishlist, id=wishlist_id, user=request.user)
    if request.method == "POST":
        form = WishlistItemForm(request.POST, request.FILES)
        if form.is_valid():
            item = form.save(commit=False)
            item.wishlist = wishlist
            item.save()
            return redirect('wishlists:wishlist_detail', pk=wishlist.id)
    else:
        form = WishlistItemForm()
    return render(request, 'wishlists/add_item.html', {'form': form, 'wishlist': wishlist})


@login_required
def edit_item(request, pk):
    item = get_object_or_404(WishlistItem, pk=pk, wishlist__user=request.user)
    if request.method == "POST":
        form = WishlistItemForm(request.POST, request.FILES, instance=item)
        if form.is_valid():
            form.save()
            return redirect('wishlists:wishlist_detail', pk=item.wishlist.id)
    else:
        form = WishlistItemForm(instance=item)
    return render(request, 'wishlists/edit_item.html', {'form': form, 'item': item})


@login_required
def delete_item(request, pk):
    item = get_object_or_404(WishlistItem, pk=pk, wishlist__user=request.user)
    wishlist_id = item.wishlist.id
    if request.method == "POST":
        item.delete()
        return redirect('wishlists:wishlist_detail', pk=wishlist_id)
    return render(request, 'wishlists/delete_item.html', {'item': item})


@login_required
def share_wishlist(request, wishlist_id):
    wishlist = get_viewable_wishlist_or_404(request.user, id=wishlist_id)
    share_url = request.build_absolute_uri(reverse('wishlists:wishlist_detail', args=[wishlist.id]))
    return render(request, 'wishlists/share_wishlist.html', {'wishlist': wishlist, 'share_url': share_url})
