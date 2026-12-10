from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from urllib.parse import quote

from .forms import GroupForm, LikesForm, WishForm
from .models import Assignment, Exclusion, Group, Membership, Profile, Wish
from .services import (
    DISLIKE_PROMPTS, LIKE_PROMPTS, MIN_MEMBERS_TO_DRAW, DrawError, draw_if_due, draw_names,
    members_without_wishes,
)


def _entry(group, user):
    return Membership.objects.get_or_create(group=group, user=user)[0]


def _join_url(request, group):
    return request.build_absolute_uri(reverse('join_link', args=[group.join_code]))


def _group_url(group, anchor=''):
    return reverse('groups:group_detail', args=[group.id]) + anchor


def _join_problem(group):
    """Why nobody new can join `group` right now, or None if they can."""
    if group.names_drawn:
        return "Names have already been drawn for this group, so it's closed to new members."
    if not group.registration_open:
        return "Sign-ups for this group have closed."
    if group.members.count() >= group.group_members_limit:
        return "This group is full."
    return None


def _add_member(request, group):
    """Join `group` as request.user. Returns True on success; adds a message either way."""
    user = request.user
    if group.members.filter(id=user.id).exists():
        messages.info(request, f"You're already in {group.name}.")
        return True
    problem = _join_problem(group)
    if problem:
        messages.error(request, problem)
        return False
    group.members.add(user)
    _entry(group, user)
    messages.success(request, f"You joined {group.name}! Now tell your Santa what you'd love, and what to avoid.")
    return True


def _remove_from_group(group, user):
    group.members.remove(user)
    Membership.objects.filter(group=group, user=user).delete()
    Exclusion.objects.filter(group=group, user_a=user).delete()
    Exclusion.objects.filter(group=group, user_b=user).delete()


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
    if request.user.is_authenticated:
        if group.members.filter(id=request.user.id).exists() or not _join_problem(group):
            _add_member(request, group)
            return redirect('groups:group_detail', group_id=group.id)
    # Logged out, or can't join: show the invite with the reason spelled out.
    return render(request, 'groups/join_landing.html', {
        'group': group, 'next': quote(request.get_full_path()), 'problem': _join_problem(group),
    })


@login_required
def group_detail(request, group_id):
    # Only members (the admin is always a member) can open a group.
    group = get_object_or_404(Group, id=group_id, members=request.user)
    draw_if_due(group)  # names are drawn automatically once the reveal time passes
    user = request.user
    entry = _entry(group, user)
    is_admin = user == group.admin

    # Only ever look up who *you* give to. Nobody can see who gives to them.
    as_santa = Assignment.objects.filter(group=group, giver=user).select_related('receiver').first()
    giftee_entry = Membership.objects.filter(group=group, user=as_santa.receiver).first() if as_santa else None

    members = list(group.members.order_by('first_name', 'username'))
    context = {
        'group': group,
        'entry': entry,
        'wishes': entry.wishes.all(),
        'wish_form': WishForm(),
        'likes_form': LikesForm(instance=entry),
        'like_prompts': LIKE_PROMPTS,
        'dislike_prompts': DISLIKE_PROMPTS,
        'as_santa': as_santa,
        'giftee_entry': giftee_entry,
        'members': members,
        'member_count': len(members),
        'min_members': MIN_MEMBERS_TO_DRAW,
        'join_url': _join_url(request, group) if is_admin else '',
        'is_admin': is_admin,
    }
    if is_admin:
        missing = set(members_without_wishes(group).values_list('id', flat=True))
        context.update({
            'tracker': [{'user': m, 'has_wishes': m.id not in missing} for m in members],
            'exclusions': group.exclusions.select_related('user_a', 'user_b'),
            'enough_members': len(members) >= MIN_MEMBERS_TO_DRAW,
        })
    return render(request, 'groups/group_detail.html', context)


@login_required
@require_POST
def leave_group(request, group_id):
    group = get_object_or_404(Group, id=group_id, members=request.user)
    if group.names_drawn or not group.registration_open:
        messages.error(request, "Sign-ups have closed for this group, so you can't leave it now.")
    elif group.admin == request.user:
        messages.error(request, "Admins can't leave their own group.")
    else:
        _remove_from_group(group, request.user)
        messages.success(request, f"You left {group.name}.")
        return redirect('accounts:dashboard')
    return redirect('groups:group_detail', group_id=group_id)


# ---------------------------------------------------------------- wishes, likes, dislikes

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
    return redirect(_group_url(group, '#my-wishes'))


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
    form = LikesForm(request.POST, instance=_entry(group, request.user))
    if form.is_valid():
        form.save()
        messages.success(request, "Saved. Your Santa will see this.")
    return redirect(_group_url(group, '#my-likes'))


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
        _remove_from_group(group, member)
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
    """Open sign-ups again with a new reveal time. After a draw, this cancels it (with confirmation)."""
    group = _admin_group(request, group_id)
    try:
        deadline = forms.DateTimeField().clean(request.POST.get('registration_deadline'))
    except forms.ValidationError:
        deadline = None
    if deadline is None or deadline <= timezone.now():
        messages.error(request, "Pick a new date and time in the future.")
        return redirect(_group_url(group, '#admin'))
    if group.names_drawn:
        if request.POST.get('confirm_cancel_draw') != 'yes':
            messages.error(request, "Tick the box to confirm: reopening cancels the current draw.")
            return redirect(_group_url(group, '#admin'))
        group.assignments.all().delete()
        group.drawn_at = None
    group.registration_deadline = deadline
    group.save()
    messages.success(request, f"Sign-ups are open again until {timezone.localtime(deadline):%d %b, %H:%M}.")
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
    return redirect(_group_url(group, '#admin'))


@login_required
@require_POST
def delete_exclusion(request, group_id, exclusion_id):
    group = _admin_group(request, group_id)
    Exclusion.objects.filter(group=group, id=exclusion_id).delete()
    return redirect(_group_url(group, '#admin'))


@login_required
@require_POST
def assign_secret_santa(request, group_id):
    group = _admin_group(request, group_id)
    redraw = request.POST.get('redraw') == '1'

    if group.names_drawn and redraw and request.POST.get('confirm_redraw') != 'yes':
        messages.error(request, "Tick the box to confirm you want to throw away the current draw.")
        return redirect('groups:group_detail', group_id=group.id)

    try:
        draw_names(group, redraw=redraw)
    except DrawError as exc:
        messages.error(request, str(exc))
        return redirect('groups:group_detail', group_id=group.id)

    verb = "re-drawn" if redraw else "drawn"
    # The "draw" tag tells the page to throw confetti.
    messages.success(request, f"Names {verb}! Everyone can open the group now to see who they're gifting.",
                     extra_tags='draw')
    return redirect('groups:group_detail', group_id=group.id)


# ---------------------------------------------------------------- CSV + site owner panel

def _csv_response(filename, header, rows):
    import csv
    from django.http import HttpResponse
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('﻿')  # so Excel opens names with accents correctly
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def _safe(value):
    """Stop spreadsheet apps from treating a typed value as a formula."""
    value = str(value or '')
    return "'" + value if value[:1] in ('=', '+', '-', '@') else value


@login_required
def members_csv(request, group_id):
    """Organiser download: everyone in the group with their food preferences. No assignments."""
    group = _admin_group(request, group_id)
    rows = [
        [_safe(m.display_name), _safe(m.email), m.get_food_preference_display(), _safe(m.food_notes),
         timezone.localtime(m.date_joined).strftime('%Y-%m-%d')]
        for m in group.members.order_by('first_name', 'username')
    ]
    slug = ''.join(ch if ch.isalnum() else '-' for ch in group.name).strip('-')[:40] or 'group'
    return _csv_response(f'{slug}-members.csv', ['Name', 'Email', 'Food preference', 'Food notes', 'Signed up'], rows)


def _site_owner(request):
    if not (request.user.is_authenticated and request.user.is_superuser):
        raise Http404
    return request.user


@login_required
def owner_panel(request):
    """Site owner only: every group, every member, and who gives to whom."""
    _site_owner(request)
    groups = Group.objects.select_related('admin').prefetch_related('members').order_by('-created_at')
    giving = {}
    for a in Assignment.objects.select_related('giver', 'receiver'):
        giving[(a.group_id, a.giver_id)] = a.receiver
    data = [{
        'group': g,
        'rows': [{'member': m, 'gives_to': giving.get((g.id, m.id))}
                 for m in sorted(g.members.all(), key=lambda u: u.display_name.lower())],
    } for g in groups]
    people = get_user_model().objects.order_by('first_name', 'email')
    return render(request, 'groups/owner_panel.html', {'data': data, 'people': people})


@login_required
@require_POST
def owner_reset_link(request, user_id):
    """Site owner makes a one-time "choose your password" link to send to someone who forgot theirs."""
    from accounts.password_links import password_link_path
    _site_owner(request)
    person = get_object_or_404(get_user_model(), id=user_id)
    link = request.build_absolute_uri(password_link_path(person))
    return render(request, 'groups/owner_reset_link.html', {'person': person, 'link': link})


@login_required
def owner_csv(request):
    _site_owner(request)
    giving = {(a.group_id, a.giver_id): a.receiver for a in Assignment.objects.select_related('receiver')}
    rows = []
    for g in Group.objects.prefetch_related('members').order_by('name'):
        for m in sorted(g.members.all(), key=lambda u: u.display_name.lower()):
            r = giving.get((g.id, m.id))
            rows.append([_safe(g.name), _safe(m.display_name), _safe(m.email), m.get_food_preference_display(),
                         _safe(m.food_notes), _safe(r.display_name) if r else ''])
    return _csv_response('wishnet-all-assignments.csv',
                         ['Group', 'Name', 'Email', 'Food preference', 'Food notes', 'Gives a gift to'], rows)
