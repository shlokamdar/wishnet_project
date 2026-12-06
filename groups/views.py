from urllib.parse import quote

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .emails import send_assignment_emails, send_reminder_emails, send_welcome_email
from .forms import GroupForm, PreferencesForm, WishForm
from .models import Assignment, Exclusion, Group, Membership, Message, Profile, Wish
from .services import (
    MIN_MEMBERS_TO_DRAW, DrawError, draw_names, giftee_for, members_without_wishes, santa_assignment_for,
)


def _entry(group, user):
    return Membership.objects.get_or_create(group=group, user=user)[0]


def _join_url(request, group):
    return request.build_absolute_uri(reverse('join_link', args=[group.join_code]))


def _add_member(request, group):
    """Join `group` as request.user. Returns True on success; adds a message either way."""
    user = request.user
    if group.members.filter(id=user.id).exists():
        messages.info(request, f"You're already in {group.name}.")
        return True
    if group.names_drawn:
        messages.error(request, "Names have already been drawn for this group, so it's closed to new members.")
    elif not group.registration_open:
        messages.error(request, "Sign-ups for this group have closed.")
    elif group.members.count() >= group.group_members_limit:
        messages.error(request, "This group is full.")
    else:
        group.members.add(user)
        _entry(group, user)
        send_welcome_email(group, user, request)
        messages.success(request, f"You joined {group.name}! Now add a few wishes for your Santa.")
        return True
    return False


# ---------------------------------------------------------------- groups

@login_required
def create_group(request):
    if request.method == "POST":
        form = GroupForm(request.POST)
        if form.is_valid():
            group = form.save(commit=False)
            group.admin = request.user
            group.save()
            group.members.add(request.user)
            _entry(group, request.user)
            Profile.objects.get_or_create(user=request.user)
            messages.success(request, f"{group.name} is ready! Share the join link below with everyone.")
            return redirect('groups:group_detail', group_id=group.id)
    else:
        form = GroupForm()
    return render(request, 'groups/create_group.html', {'form': form})


@login_required
def join_group(request):
    if request.method == "POST":
        code = request.POST.get('group_code', '').strip().upper()
        group = Group.objects.filter(join_code=code).first()
        if group is None:
            messages.error(request, "That code doesn't match any group. Check it and try again.")
        elif _add_member(request, group):
            return redirect('groups:group_detail', group_id=group.id)
    return render(request, 'groups/join_group.html')


def join_link(request, code):
    """The shareable link: sign up or log in if needed, then join."""
    group = Group.objects.filter(join_code=code.upper()).first()
    if group is None:
        raise Http404
    if not request.user.is_authenticated:
        return render(request, 'groups/join_landing.html', {
            'group': group, 'next': quote(request.get_full_path()),
        })
    if _add_member(request, group):
        return redirect('groups:group_detail', group_id=group.id)
    return redirect('accounts:dashboard')


@login_required
def group_detail(request, group_id):
    # Only members (the admin is always a member) can open a group.
    group = get_object_or_404(Group, id=group_id, members=request.user)
    user = request.user
    entry = _entry(group, user)
    is_admin = user == group.admin

    # Only ever look up who *you* give to. The receiver side is used only for
    # the chat link, never to show a name (until the admin reveals).
    as_santa = Assignment.objects.filter(group=group, giver=user).select_related('receiver').first()
    as_giftee = santa_assignment_for(group, user)
    giftee_entry = Membership.objects.filter(group=group, user=as_santa.receiver).first() if as_santa else None

    members = list(group.members.order_by('first_name', 'username'))
    context = {
        'group': group,
        'entry': entry,
        'wishes': entry.wishes.all(),
        'wish_form': WishForm(),
        'prefs_form': PreferencesForm(instance=entry),
        'as_santa': as_santa,
        'as_giftee': as_giftee,
        'giftee_entry': giftee_entry,
        'members': members,
        'member_count': len(members),
        'min_members': MIN_MEMBERS_TO_DRAW,
        'join_url': _join_url(request, group),
        'is_admin': is_admin,
    }
    if is_admin:
        missing = set(members_without_wishes(group).values_list('id', flat=True))
        context.update({
            'tracker': [{'user': m, 'has_wishes': m.id not in missing} for m in members],
            'missing_count': len(missing),
            'exclusions': group.exclusions.select_related('user_a', 'user_b'),
            'enough_members': len(members) >= MIN_MEMBERS_TO_DRAW,
            'can_draw': len(members) >= MIN_MEMBERS_TO_DRAW and not group.registration_open,
        })
    return render(request, 'groups/group_detail.html', context)


@login_required
def user_groups(request):
    return redirect('accounts:dashboard')


@login_required
@require_POST
def leave_group(request, group_id):
    group = get_object_or_404(Group, id=group_id, members=request.user)
    if group.names_drawn:
        messages.error(request, "Names have already been drawn, so you can't leave this group.")
    elif group.admin == request.user:
        messages.error(request, "Admins can't leave their own group.")
    else:
        group.members.remove(request.user)
        Membership.objects.filter(group=group, user=request.user).delete()
        Exclusion.objects.filter(group=group, user_a=request.user).delete()
        Exclusion.objects.filter(group=group, user_b=request.user).delete()
        messages.success(request, f"You left {group.name}.")
        return redirect('accounts:dashboard')
    return redirect('groups:group_detail', group_id=group_id)


# ---------------------------------------------------------------- wishes

@login_required
@require_POST
def add_wish(request, group_id):
    group = get_object_or_404(Group, id=group_id, members=request.user)
    form = WishForm(request.POST)
    if form.is_valid():
        wish = form.save(commit=False)
        wish.entry = _entry(group, request.user)
        wish.save()
        messages.success(request, "Wish added.")
    else:
        messages.error(request, "Please write what you'd like (and check the link starts with https://).")
    return redirect(reverse('groups:group_detail', args=[group.id]) + '#my-wishes')


@login_required
@require_POST
def delete_wish(request, group_id, wish_id):
    wish = get_object_or_404(Wish, id=wish_id, entry__group_id=group_id, entry__user=request.user)
    wish.delete()
    return redirect(reverse('groups:group_detail', args=[group_id]) + '#my-wishes')


@login_required
@require_POST
def save_preferences(request, group_id):
    group = get_object_or_404(Group, id=group_id, members=request.user)
    form = PreferencesForm(request.POST, instance=_entry(group, request.user))
    if form.is_valid():
        form.save()
        messages.success(request, "Preferences saved.")
    return redirect(reverse('groups:group_detail', args=[group.id]) + '#my-wishes')


# ---------------------------------------------------------------- admin

def _admin_group(request, group_id):
    return get_object_or_404(Group, id=group_id, admin=request.user)


@login_required
@require_POST
def remove_member(request, group_id):
    group = _admin_group(request, group_id)
    member = get_object_or_404(group.members, id=request.POST.get('member_id'))
    if group.names_drawn:
        messages.error(request, "Names have already been drawn, so members can't be removed.")
    elif member == group.admin:
        messages.error(request, "The admin can't be removed from their own group.")
    else:
        group.members.remove(member)
        Membership.objects.filter(group=group, user=member).delete()
        Exclusion.objects.filter(group=group, user_a=member).delete()
        Exclusion.objects.filter(group=group, user_b=member).delete()
        messages.success(request, f"{member} was removed from the group.")
    return redirect('groups:group_detail', group_id=group.id)


@login_required
@require_POST
def close_registration(request, group_id):
    group = _admin_group(request, group_id)
    if group.registration_open:
        group.registration_deadline = timezone.now()
        group.save(update_fields=['registration_deadline', 'updated_at'])
        messages.success(request, "Sign-ups are closed. You can draw names now.")
    return redirect('groups:group_detail', group_id=group.id)


@login_required
@require_POST
def reopen_registration(request, group_id):
    """Open sign-ups again with a new deadline. After a draw, this cancels the draw (with confirmation)."""
    group = _admin_group(request, group_id)
    try:
        deadline = forms.DateTimeField().clean(request.POST.get('registration_deadline'))
    except forms.ValidationError:
        deadline = None
    if deadline is None or deadline <= timezone.now():
        messages.error(request, "Pick a new deadline in the future.")
        return redirect(reverse('groups:group_detail', args=[group.id]) + '#admin')
    if group.names_drawn:
        if request.POST.get('confirm_cancel_draw') != 'yes':
            messages.error(request, "Tick the box to confirm: reopening cancels the current draw and its chats.")
            return redirect(reverse('groups:group_detail', args=[group.id]) + '#admin')
        group.assignments.all().delete()  # also deletes their chat messages
        group.drawn_at = None
        group.revealed_at = None
    group.registration_deadline = deadline
    group.reminder_sent_at = None
    group.save()
    messages.success(request, f"Sign-ups are open again until {timezone.localtime(deadline):%d %b, %H:%M}.")
    return redirect('groups:group_detail', group_id=group.id)


@login_required
@require_POST
def send_reminders(request, group_id):
    group = _admin_group(request, group_id)
    sent = send_reminder_emails(group, members_without_wishes(group), request)
    messages.success(request, f"Sent {sent} reminder email{'s' if sent != 1 else ''}.")
    return redirect('groups:group_detail', group_id=group.id)


@login_required
@require_POST
def add_exclusion(request, group_id):
    group = _admin_group(request, group_id)
    a = group.members.filter(id=request.POST.get('user_a')).first()
    b = group.members.filter(id=request.POST.get('user_b')).first()
    if not a or not b or a == b:
        messages.error(request, "Pick two different members.")
    else:
        a, b = sorted([a, b], key=lambda u: u.id)
        try:
            Exclusion.objects.create(group=group, user_a=a, user_b=b)
            note = " Re-draw names for this to take effect." if group.names_drawn else ""
            messages.success(request, f"{a} and {b} won't draw each other.{note}")
        except IntegrityError:
            messages.info(request, "That rule already exists.")
    return redirect(reverse('groups:group_detail', args=[group.id]) + '#admin')


@login_required
@require_POST
def delete_exclusion(request, group_id, exclusion_id):
    group = _admin_group(request, group_id)
    Exclusion.objects.filter(group=group, id=exclusion_id).delete()
    return redirect(reverse('groups:group_detail', args=[group.id]) + '#admin')


@login_required
@require_POST
def assign_secret_santa(request, group_id):
    group = _admin_group(request, group_id)
    redraw = request.POST.get('redraw') == '1'

    if group.names_drawn and redraw and request.POST.get('confirm_redraw') != 'yes':
        messages.error(request, "Tick the box to confirm you want to throw away the current draw.")
        return redirect('groups:group_detail', group_id=group.id)
    if group.registration_open:
        messages.error(request, "Sign-ups are still open. Wait for the deadline or close sign-ups first.")
        return redirect('groups:group_detail', group_id=group.id)

    try:
        draw_names(group, redraw=redraw)
    except DrawError as exc:
        messages.error(request, str(exc))
        return redirect('groups:group_detail', group_id=group.id)

    group.refresh_from_db()
    try:
        sent = send_assignment_emails(group, request)
        note = f" {sent} email{'s' if sent != 1 else ''} sent."
    except Exception:  # SMTP trouble shouldn't undo a finished draw.
        note = " (Emails couldn't be sent — everyone can still see their giftee here.)"
    verb = "re-drawn" if redraw else "drawn"
    # The "draw" tag tells the page to throw confetti.
    messages.success(request, f"Names {verb}!{note}", extra_tags='draw')
    return redirect('groups:group_detail', group_id=group.id)


@login_required
@require_POST
def reveal_santas(request, group_id):
    group = _admin_group(request, group_id)
    if group.names_drawn and not group.revealed:
        group.revealed_at = timezone.now()
        group.save(update_fields=['revealed_at', 'updated_at'])
        messages.success(request, "Santas revealed! Everyone can now see who their Santa was.", extra_tags='draw')
    return redirect('groups:group_detail', group_id=group.id)


# ---------------------------------------------------------------- gift status

@login_required
@require_POST
def gift_status(request, assignment_id):
    a = get_object_or_404(Assignment, id=assignment_id)
    if a.giver_id == request.user.id:
        a.gift_sent = not a.gift_sent
    elif a.receiver_id == request.user.id:
        a.gift_received = not a.gift_received
    else:
        raise Http404
    a.save(update_fields=['gift_sent', 'gift_received'])
    return redirect('groups:group_detail', group_id=a.group_id)


# ---------------------------------------------------------------- anonymous chat

def _chat_role(request, assignment_id):
    """(assignment, is_santa) for a chat the user belongs to, else 404."""
    a = get_object_or_404(Assignment.objects.select_related('group', 'giver', 'receiver'), id=assignment_id)
    if a.giver_id == request.user.id:
        return a, True
    if a.receiver_id == request.user.id:
        return a, False
    raise Http404


def _identity_hints(user):
    """Words that would give a Santa away if they typed them."""
    hints = {user.email.lower(), user.email.split('@')[0].lower(), user.username.lower(), user.first_name.lower()}
    return {h for h in hints if len(h) >= 3}


def _serialize(messages_qs, is_santa):
    return [{
        'id': m.id,
        'mine': m.from_santa == is_santa,
        'text': m.text,
        'time': timezone.localtime(m.created_at).strftime('%d %b, %H:%M'),
    } for m in messages_qs]


@login_required
def chat(request, assignment_id):
    a, is_santa = _chat_role(request, assignment_id)
    if is_santa:
        other_name = str(a.receiver)
    elif a.group.revealed:
        other_name = f"{a.giver} (your Santa)"
    else:
        other_name = "Your Secret Santa"
    return render(request, 'groups/chat.html', {
        'assignment': a, 'group': a.group, 'is_santa': is_santa, 'other_name': other_name,
    })


@login_required
def chat_messages(request, assignment_id):
    a, is_santa = _chat_role(request, assignment_id)

    if request.method == 'POST':
        text = request.POST.get('text', '').strip()[:1000]
        if not text:
            return JsonResponse({'error': 'Message is empty.'}, status=400)
        if is_santa and not a.group.revealed and request.POST.get('confirm') != '1':
            lowered = text.lower()
            if any(h in lowered for h in _identity_hints(request.user)):
                return JsonResponse({'warning': "This looks like it might give you away. Send anyway?"}, status=409)
        Message.objects.create(assignment=a, from_santa=is_santa, text=text)

    # Mark the other side's messages as read.
    a.messages.filter(from_santa=not is_santa, read_at__isnull=True).update(read_at=timezone.now())

    after = request.GET.get('after') or request.POST.get('after') or 0
    try:
        after = int(after)
    except ValueError:
        after = 0
    return JsonResponse({'messages': _serialize(a.messages.filter(id__gt=after), is_santa)})
