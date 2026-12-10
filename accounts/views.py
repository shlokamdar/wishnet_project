from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from urllib.parse import quote

from groups.models import Assignment, Group, Profile
from groups.services import draw_if_due

from .forms import CustomUserCreationForm, EditProfileForm
from .models import CustomUser


def _safe_next(request, default):
    """The ?next= target if it points at this site, otherwise `default`."""
    target = request.POST.get('next') or request.GET.get('next')
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return default


def csrf_failure(request, reason=''):
    """Shown instead of Django's "CSRF verification failed" page.

    It happens when a form is older than the browser's security cookie: the Back
    button after logging in, a double tap, or a link opened in one app's browser and
    finished in another. Nothing was saved; send them back to a fresh copy of the page.
    """
    next_url = _safe_next(request, '')
    if request.user.is_authenticated and next_url:
        retry_url = next_url
    elif request.path.startswith('/accounts/') and next_url:
        retry_url = f'{request.path}?next={quote(next_url)}'
    else:
        retry_url = request.path if request.method == 'GET' else (request.META.get('HTTP_REFERER') or '')
        if not url_has_allowed_host_and_scheme(retry_url, {request.get_host()}, request.is_secure()):
            retry_url = '/'
    return render(request, 'page_expired.html', {'retry_url': retry_url}, status=403)


def index(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')
    return render(request, 'index.html')


@login_required
def dashboard(request):
    user = request.user
    groups = list(Group.objects.filter(members=user).select_related('admin').order_by('-created_at'))
    for group in groups:
        draw_if_due(group)

    giving = {
        a.group_id: a
        for a in Assignment.objects.filter(giver=user, group__in=groups).select_related('receiver')
    }
    cards = [{
        'group': group,
        'giftee': giving[group.id].receiver if group.id in giving else None,
        'has_wishes': group.entries.filter(user=user, wishes__isnull=False).exists(),
    } for group in groups]
    return render(request, 'accounts/dashboard.html', {'cards': cards})


def register(request):
    next_url = _safe_next(request, '')
    if request.user.is_authenticated:
        # Already signed in (e.g. pressed Back after signing up): just carry on.
        return redirect(next_url or 'accounts:dashboard')
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            Profile.objects.get_or_create(user=user)
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, f"Welcome to WishNet, {user.display_name}!")
            return redirect(next_url or 'accounts:dashboard')
    else:
        form = CustomUserCreationForm()
    return render(request, 'accounts/register.html', {'form': form, 'next': next_url})


def login_view(request):
    next_url = _safe_next(request, '')
    if request.user.is_authenticated:
        return redirect(next_url or 'accounts:dashboard')
    if request.method == 'POST':
        data = request.POST.copy()
        # New accounts use their email as the username, so emails log in too.
        ident = data.get('username', '').strip()
        match = CustomUser.objects.filter(email__iexact=ident).first() if '@' in ident else None
        if match:
            data['username'] = match.username
        form = AuthenticationForm(request, data=data)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f"Welcome back, {user.display_name}!")
            return redirect(next_url or 'accounts:dashboard')
        messages.error(request, 'Wrong email or password. Please try again.')
    else:
        form = AuthenticationForm()
    return render(request, 'accounts/login.html', {'form': form, 'next': next_url})


def custom_logout(request):
    logout(request)
    return redirect('/')


@login_required
def view_profile(request, user_id=None):
    # If no user_id is provided, use the logged-in user by default
    user = get_object_or_404(get_user_model(), id=user_id if user_id else request.user.id)
    is_own_profile = request.user.id == user.id
    shared_groups = Group.objects.filter(members=request.user).filter(members=user)
    return render(request, 'accounts/view_profile.html', {
        'profile_user': user,
        'is_own_profile': is_own_profile,
        'shared_groups': shared_groups if not is_own_profile else Group.objects.filter(members=user),
        'wishlist_count': user.wishlists.count(),
        'shared_count': user.wishlists.exclude(share_token=None).count(),
    })





@login_required
def edit_profile(request):
    form = EditProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect('accounts:view_profile', user_id=request.user.id)
    return render(request, 'accounts/edit_profile.html', {'form': form})
