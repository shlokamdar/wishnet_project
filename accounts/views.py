import hmac
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from groups.models import Assignment, Group, Message, Profile

from .forms import CustomUserCreationForm, PasswordResetEmailForm
from .models import CustomUser


def _safe_next(request, default):
    """The ?next= target if it points at this site, otherwise `default`."""
    target = request.POST.get('next') or request.GET.get('next')
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return default


def index(request):
    if request.user.is_authenticated:
        return redirect('accounts:dashboard')
    return render(request, 'index.html')


@login_required
def dashboard(request):
    user = request.user
    groups = list(Group.objects.filter(members=user).select_related('admin').order_by('-created_at'))

    giving = {
        a.group_id: a
        for a in Assignment.objects.filter(giver=user, group__in=groups).select_related('receiver')
    }
    receiving = {a.group_id: a for a in Assignment.objects.filter(receiver=user, group__in=groups)}

    cards = []
    for group in groups:
        as_santa = giving.get(group.id)
        as_giftee = receiving.get(group.id)
        unread = 0
        if as_santa:
            unread += Message.objects.filter(assignment=as_santa, from_santa=False, read_at__isnull=True).count()
        if as_giftee:
            unread += Message.objects.filter(assignment=as_giftee, from_santa=True, read_at__isnull=True).count()
        cards.append({
            'group': group,
            'giftee': as_santa.receiver if as_santa else None,
            'as_santa': as_santa,
            'as_giftee': as_giftee,
            'unread': unread,
            'has_wishes': group.entries.filter(user=user, wishes__isnull=False).exists(),
        })

    return render(request, 'accounts/dashboard.html', {'cards': cards})


def register(request):
    next_url = _safe_next(request, '')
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


OTP_TTL_SECONDS = 10 * 60
OTP_MAX_ATTEMPTS = 5
RESET_SESSION_KEYS = (
    'reset_otp', 'reset_user_id', 'reset_otp_created',
    'reset_otp_attempts', 'reset_verified_user_id',
)


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def _clear_reset_session(request):
    for key in RESET_SESSION_KEYS:
        request.session.pop(key, None)


def forgot_password(request):
    if request.method == "POST":
        form = PasswordResetEmailForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            _clear_reset_session(request)
            user = CustomUser.objects.filter(email__iexact=email).first()
            if user:
                otp = generate_otp()
                request.session['reset_otp'] = otp
                request.session['reset_user_id'] = user.id
                request.session['reset_otp_created'] = time.time()
                request.session['reset_otp_attempts'] = 0
                send_mail(
                    'Your WishNet password reset code',
                    f'Your code to reset your WishNet password is: {otp}\n\n'
                    f'It expires in {OTP_TTL_SECONDS // 60} minutes. '
                    'If you did not ask for this, you can ignore this email.',
                    settings.DEFAULT_FROM_EMAIL,
                    [user.email],
                    fail_silently=False,
                )
            # Same response whether or not the email exists, so this form
            # can't be used to find out who has an account.
            messages.info(request, "If an account uses that email, we've sent it a 6-digit code.")
            return redirect('accounts:verify_otp')
    else:
        form = PasswordResetEmailForm()
    return render(request, "accounts/forgot_password.html", {'form': form})


def verify_otp(request):
    if request.method == 'POST':
        otp_stored = request.session.get('reset_otp')
        created = request.session.get('reset_otp_created', 0)
        attempts = request.session.get('reset_otp_attempts', 0)

        if not otp_stored or time.time() - created > OTP_TTL_SECONDS or attempts >= OTP_MAX_ATTEMPTS:
            _clear_reset_session(request)
            messages.error(request, "That code has expired. Please request a new one.")
            return redirect('accounts:forgot_password')

        otp_entered = request.POST.get('otp', '').strip()
        if hmac.compare_digest(otp_entered, otp_stored):
            user_id = request.session.get('reset_user_id')
            _clear_reset_session(request)
            request.session['reset_verified_user_id'] = user_id
            return redirect('accounts:reset_password')

        request.session['reset_otp_attempts'] = attempts + 1
        messages.error(request, "Invalid code.")
    return render(request, 'accounts/verify_otp.html')


def reset_password(request):
    # Only reachable after verify_otp has stored the verified user in this session.
    user_id = request.session.get('reset_verified_user_id')
    user = CustomUser.objects.filter(id=user_id).first() if user_id else None
    if user is None:
        messages.error(request, "Please verify your email code first.")
        return redirect('accounts:forgot_password')

    if request.method == 'POST':
        form = SetPasswordForm(user=user, data=request.POST)
        if form.is_valid():
            form.save()
            _clear_reset_session(request)
            messages.success(request, "Your password has been reset. Please log in.")
            return redirect('accounts:login')
    else:
        form = SetPasswordForm(user=user)
    return render(request, 'accounts/reset_password.html', {'form': form})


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
    if request.method == 'POST':
        # Retrieve user data and update the profile
        user = request.user
        user.username = request.POST.get('username')
        user.email = request.POST.get('email')

        # Update the profile picture if provided
        if request.FILES.get('profile_picture'):
            user.profile_picture = request.FILES['profile_picture']

        user.bio = request.POST.get('bio', user.bio)
        user.date_of_birth = request.POST.get('date_of_birth', user.date_of_birth)
        user.pseudoname = request.POST.get('pseudoname', user.pseudoname)

        user.save()  # Save changes to the user profile

        return redirect('accounts:view_profile', user_id=user.id)  # Redirect to the view profile page

    return render(request, 'accounts/edit_profile.html')

