from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from django.test import TestCase
from django.urls import reverse

from .models import Group

User = get_user_model()


class GroupPermissionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin', 'admin@example.com', 'pw-Passw0rd!')
        self.member = User.objects.create_user('member', 'member@example.com', 'pw-Passw0rd!')
        self.outsider = User.objects.create_user('outsider', 'out@example.com', 'pw-Passw0rd!')
        self.group = Group.objects.create(name='Office', admin=self.admin, budget_limit=1000)
        self.group.members.add(self.admin, self.member)

    def test_outsider_cannot_open_group_or_see_join_code(self):
        self.client.force_login(self.outsider)
        resp = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertEqual(resp.status_code, 404)

    def test_member_can_open_group(self):
        self.client.force_login(self.member)
        resp = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertEqual(resp.status_code, 200)

    def test_non_admin_cannot_remove_members(self):
        self.client.force_login(self.member)
        resp = self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.admin.id})
        self.assertEqual(resp.status_code, 404)
        self.assertIn(self.admin, self.group.members.all())

    def test_admin_cannot_remove_themselves(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.admin.id})
        self.assertIn(self.admin, self.group.members.all())

    def test_admin_can_remove_member(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.member.id})
        self.assertNotIn(self.member, self.group.members.all())

    def test_draw_requires_post(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('groups:assign_secret_santa', args=[self.group.id]))
        self.assertEqual(resp.status_code, 405)


from django.db import IntegrityError, transaction

from .models import Assignment
from .services import MIN_MEMBERS_TO_DRAW, DrawError, draw_names, giftee_for


def make_users(prefix, n):
    return [User.objects.create_user(f'{prefix}{i}', f'{prefix}{i}@example.com', 'pw-Passw0rd!') for i in range(n)]


class DrawTests(TestCase):
    def setUp(self):
        self.people = make_users('p', 6)
        self.group = Group.objects.create(name='Office', admin=self.people[0], budget_limit=500)
        self.group.members.add(*self.people)

    def assert_valid_draw(self, group, members):
        pairs = list(Assignment.objects.filter(group=group).values_list('giver_id', 'receiver_id'))
        givers = [g for g, _ in pairs]
        receivers = [r for _, r in pairs]
        ids = sorted(m.id for m in members)
        self.assertEqual(sorted(givers), ids, "everyone gives exactly once")
        self.assertEqual(sorted(receivers), ids, "everyone receives exactly once")
        self.assertTrue(all(g != r for g, r in pairs), "nobody draws themselves")

    def test_draw_is_valid_many_times(self):
        for _ in range(50):
            draw_names(self.group, redraw=True)
            self.assert_valid_draw(self.group, self.people)

    def test_minimum_group_size_draw_is_valid(self):
        small = Group.objects.create(name='Small', admin=self.people[0])
        small.members.add(*self.people[:MIN_MEMBERS_TO_DRAW])
        for _ in range(20):
            draw_names(small, redraw=True)
            self.assert_valid_draw(small, self.people[:MIN_MEMBERS_TO_DRAW])

    def test_too_few_members_refused(self):
        pair = Group.objects.create(name='Pair', admin=self.people[0])
        pair.members.add(*self.people[:2])
        with self.assertRaises(DrawError):
            draw_names(pair)
        self.assertFalse(Assignment.objects.filter(group=pair).exists())
        pair.refresh_from_db()
        self.assertFalse(pair.names_drawn)

    def test_second_draw_needs_redraw_flag(self):
        draw_names(self.group)
        before = set(Assignment.objects.filter(group=self.group).values_list('giver_id', 'receiver_id'))
        with self.assertRaises(DrawError):
            draw_names(self.group)
        after = set(Assignment.objects.filter(group=self.group).values_list('giver_id', 'receiver_id'))
        self.assertEqual(before, after)

    def test_user_in_two_groups_keeps_separate_giftees(self):
        shared = self.people[1]
        other_people = make_users('q', 4)
        other = Group.objects.create(name='Family', admin=other_people[0])
        other.members.add(shared, *other_people)

        draw_names(self.group)
        first_giftee = giftee_for(self.group, shared)
        draw_names(other)

        self.assertEqual(giftee_for(self.group, shared), first_giftee, "second draw must not overwrite the first")
        self.assertIn(giftee_for(other, shared), other.members.all())
        self.assert_valid_draw(self.group, self.people)
        self.assert_valid_draw(other, [shared, *other_people])

    def test_database_rejects_self_assignment_and_duplicates(self):
        a, b, c = self.people[:3]
        with self.assertRaises(IntegrityError), transaction.atomic():
            Assignment.objects.create(group=self.group, giver=a, receiver=a)
        Assignment.objects.create(group=self.group, giver=a, receiver=b)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Assignment.objects.create(group=self.group, giver=a, receiver=c)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Assignment.objects.create(group=self.group, giver=c, receiver=b)

    def test_creating_a_group_does_not_draw(self):
        self.client.force_login(self.people[0])
        self.client.post(reverse('groups:create_group'), {
            'name': 'New', 'budget_limit': '500', 'group_members_limit': '10',
            'registration_deadline': (timezone.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'),
        })
        group = Group.objects.get(name='New')
        self.assertFalse(group.names_drawn)
        self.assertFalse(Assignment.objects.filter(group=group).exists())


class DrawViewTests(TestCase):
    def setUp(self):
        self.admin, self.alice, self.bob, self.outsider = make_users('u', 4)
        self.group = Group.objects.create(name='Office', admin=self.admin, budget_limit=500,
                                          registration_deadline=timezone.now() - timedelta(minutes=1))
        self.group.members.add(self.admin, self.alice, self.bob)
        self.draw_url = reverse('groups:assign_secret_santa', args=[self.group.id])
        self.detail_url = reverse('groups:group_detail', args=[self.group.id])

    def test_only_admin_can_draw(self):
        for user in (self.alice, self.outsider):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.draw_url).status_code, 404)
        self.assertFalse(Assignment.objects.filter(group=self.group).exists())

    def test_admin_draw_then_redraw_needs_confirmation(self):
        self.client.force_login(self.admin)
        self.client.post(self.draw_url)
        self.group.refresh_from_db()
        first_drawn_at = self.group.drawn_at
        self.assertIsNotNone(first_drawn_at)

        # Re-draw without ticking the box does nothing.
        self.client.post(self.draw_url, {'redraw': '1'})
        self.group.refresh_from_db()
        self.assertEqual(self.group.drawn_at, first_drawn_at)

        self.client.post(self.draw_url, {'redraw': '1', 'confirm_redraw': 'yes'})
        self.group.refresh_from_db()
        self.assertGreater(self.group.drawn_at, first_drawn_at)
        self.assertEqual(Assignment.objects.filter(group=self.group).count(), 3)

    def test_page_shows_giftee_and_never_your_santa(self):
        draw_names(self.group)
        for user in (self.admin, self.alice, self.bob):
            giftee = giftee_for(self.group, user)
            santa = Assignment.objects.get(group=self.group, receiver=user).giver
            self.client.force_login(user)
            resp = self.client.get(self.detail_url)
            self.assertEqual(resp.context['as_santa'].receiver, giftee)
            # In a group of 3 your santa is also the third person, who appears
            # in the member list, so check the giftee card specifically.
            card = resp.content.decode().split('Dear Santa')[0]
            self.assertIn(f'<h2 class="postcard-to">{giftee.username}</h2>', card)
            self.assertNotIn(f'<h2 class="postcard-to">{santa.username}</h2>', card)

    def test_membership_frozen_after_draw(self):
        draw_names(self.group)

        self.client.force_login(self.outsider)
        self.client.post(reverse('groups:join_group'), {'group_code': self.group.join_code})
        self.assertNotIn(self.outsider, self.group.members.all())

        self.client.force_login(self.alice)
        self.client.post(reverse('groups:leave_group', args=[self.group.id]))
        self.assertIn(self.alice, self.group.members.all())

        self.client.force_login(self.admin)
        self.client.post(reverse('groups:remove_member', args=[self.group.id]), {'member_id': self.bob.id})
        self.assertIn(self.bob, self.group.members.all())

    def test_join_and_leave_work_before_draw(self):
        self.group.registration_deadline = timezone.now() + timedelta(days=1)
        self.group.save()
        self.client.force_login(self.outsider)
        self.client.post(reverse('groups:join_group'), {'group_code': self.group.join_code.lower()})
        self.assertIn(self.outsider, self.group.members.all())
        self.client.post(reverse('groups:leave_group', args=[self.group.id]))
        self.assertNotIn(self.outsider, self.group.members.all())


from django.core import mail

from .models import Exclusion, Membership, Wish


class FlowTests(TestCase):
    """The full flow: create, join by link, wishes, reveal day, check in to see who you gift."""

    def setUp(self):
        self.admin, self.alice, self.bob, self.carol = make_users('f', 4)
        self.group = Group.objects.create(name='Family', admin=self.admin, budget_limit=1000,
                                          registration_deadline=timezone.now() + timedelta(days=2))
        self.group.members.add(self.admin)

    def close(self):
        self.group.registration_deadline = timezone.now() - timedelta(minutes=1)
        self.group.save()

    def test_join_link_for_new_visitor_signs_up_and_joins(self):
        link = reverse('join_link', args=[self.group.join_code])
        resp = self.client.get(link)
        self.assertContains(resp, 'Sign up and join')
        resp = self.client.post(reverse('accounts:register'), {
            'first_name': 'Dana', 'email': 'dana@example.com', 'food_preference': 'none',
            'password1': 'Snowy-Passw0rd!', 'password2': 'Snowy-Passw0rd!', 'next': link,
        })
        self.assertRedirects(resp, link, target_status_code=302)
        resp = self.client.get(link)
        dana = User.objects.get(email='dana@example.com')
        self.assertIn(dana, self.group.members.all())
        self.assertRedirects(resp, reverse('groups:group_detail', args=[self.group.id]))
        self.assertEqual(len(mail.outbox), 0, "WishNet sends no email")

    def test_login_with_email_and_unsafe_next_ignored(self):
        resp = self.client.post(reverse('accounts:login'), {
            'username': self.alice.email, 'password': 'pw-Passw0rd!', 'next': 'https://evil.example/',
        })
        self.assertRedirects(resp, reverse('accounts:dashboard'))

    def test_join_blocked_after_deadline(self):
        self.close()
        self.client.force_login(self.alice)
        self.client.get(reverse('join_link', args=[self.group.join_code]))
        self.assertNotIn(self.alice, self.group.members.all())

    def test_admin_can_draw_early_which_closes_signups(self):
        self.group.members.add(self.alice, self.bob)
        self.client.force_login(self.admin)
        self.client.post(reverse('groups:assign_secret_santa', args=[self.group.id]))
        self.group.refresh_from_db()
        self.assertTrue(self.group.names_drawn)
        self.assertFalse(self.group.registration_open)
        self.assertEqual(len(mail.outbox), 0)

    def test_names_drawn_automatically_on_reveal_day(self):
        self.group.members.add(self.alice, self.bob)
        self.client.force_login(self.alice)
        page = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertContains(page, 'Come back on reveal day')
        self.close()
        page = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        giftee = giftee_for(self.group, self.alice)
        self.assertIsNotNone(giftee)
        self.assertContains(page, "You're the Secret Santa for")
        self.assertContains(page, str(giftee))
        self.assertEqual(len(mail.outbox), 0)

    def test_dashboard_draws_and_shows_giftee(self):
        self.group.members.add(self.alice, self.bob)
        self.close()
        self.client.force_login(self.bob)
        page = self.client.get(reverse('accounts:dashboard'))
        self.assertContains(page, "You're gifting")
        self.assertContains(page, str(giftee_for(self.group, self.bob)))

    def test_nobody_can_see_who_their_santa_is(self):
        self.group.members.add(self.alice, self.bob)
        self.close()
        draw_names(self.group)
        for user in (self.admin, self.alice, self.bob):
            self.client.force_login(user)
            santa = Assignment.objects.get(group=self.group, receiver=user).giver
            giftee = giftee_for(self.group, user)
            page = self.client.get(reverse('groups:group_detail', args=[self.group.id])).content.decode()
            # In a 3-person loop your santa is also a member, so check the reveal card only.
            reveal = page.split("You're the Secret Santa for", 1)[1].split('Dear Santa', 1)[0]
            self.assertIn(str(giftee), reveal)
            if santa != giftee:
                self.assertNotIn(str(santa), reveal)

    def test_wishes_are_per_member_and_visible_to_santa(self):
        self.group.members.add(self.alice, self.bob)
        self.client.force_login(self.alice)
        self.client.post(reverse('groups:add_wish', args=[self.group.id]), {'text': 'Fuzzy socks'})
        self.client.post(reverse('groups:save_preferences', args=[self.group.id]),
                         {'preferences': 'Anything green', 'dislikes': 'Allergic to nuts'})
        self.close()
        draw_names(self.group)
        santa = Assignment.objects.get(group=self.group, receiver=self.alice).giver
        self.client.force_login(santa)
        resp = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertContains(resp, 'Fuzzy socks')
        self.assertContains(resp, 'Anything green')
        self.assertContains(resp, 'Allergic to nuts')

    def test_love_and_avoid_prompts_shown(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('groups:group_detail', args=[self.group.id]))
        self.assertContains(page, "allergic to")
        self.assertContains(page, "Not a fan of the colour")

    def test_cannot_delete_someone_elses_wish(self):
        self.group.members.add(self.alice, self.bob)
        wish = Wish.objects.create(entry=Membership.objects.create(group=self.group, user=self.alice), text='Book')
        self.client.force_login(self.bob)
        resp = self.client.post(reverse('groups:delete_wish', args=[self.group.id, wish.id]))
        self.assertEqual(resp.status_code, 404)

    def test_exclusions_respected(self):
        self.group.members.add(self.alice, self.bob, self.carol)
        Exclusion.objects.create(group=self.group, user_a=self.alice, user_b=self.bob)
        Exclusion.objects.create(group=self.group, user_a=self.admin, user_b=self.carol)
        self.close()
        for _ in range(30):
            draw_names(self.group, redraw=True)
            for a in Assignment.objects.filter(group=self.group):
                self.assertNotIn({a.giver_id, a.receiver_id},
                                 [{self.alice.id, self.bob.id}, {self.admin.id, self.carol.id}])

    def test_impossible_exclusions_give_clear_error(self):
        self.group.members.add(self.alice, self.bob)
        Exclusion.objects.create(group=self.group, user_a=self.admin, user_b=self.alice)
        with self.assertRaises(DrawError):
            draw_names(self.group)


class ReopenTests(TestCase):
    def setUp(self):
        self.admin, self.alice, self.bob = make_users('r', 3)
        self.group = Group.objects.create(name='Office', admin=self.admin,
                                          registration_deadline=timezone.now() - timedelta(hours=1))
        self.group.members.add(self.admin, self.alice, self.bob)
        self.url = reverse('groups:reopen_registration', args=[self.group.id])
        self.new_deadline = (timezone.localtime() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')

    def test_reopen_closed_group(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'registration_deadline': self.new_deadline})
        self.group.refresh_from_db()
        self.assertTrue(self.group.registration_open)

    def test_reopen_after_draw_needs_confirmation_and_clears_draw(self):
        draw_names(self.group)
        self.client.force_login(self.admin)
        self.client.post(self.url, {'registration_deadline': self.new_deadline})
        self.group.refresh_from_db()
        self.assertTrue(self.group.names_drawn)
        self.client.post(self.url, {'registration_deadline': self.new_deadline, 'confirm_cancel_draw': 'yes'})
        self.group.refresh_from_db()
        self.assertFalse(self.group.names_drawn)
        self.assertTrue(self.group.registration_open)
        self.assertFalse(Assignment.objects.filter(group=self.group).exists())

    def test_only_admin_can_reopen(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(self.url, {'registration_deadline': self.new_deadline}).status_code, 404)


class CsvAndOwnerPanelTests(TestCase):
    def setUp(self):
        self.admin, self.alice, self.bob = make_users('c', 3)
        self.alice.food_preference, self.alice.food_notes = 'veg', 'no nuts'
        self.alice.save()
        self.group = Group.objects.create(name='Office', admin=self.admin, budget_limit=500)
        self.group.members.add(self.admin, self.alice, self.bob)
        draw_names(self.group)

    def test_organiser_downloads_names_and_food_but_not_assignments(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('groups:members_csv', args=[self.group.id]))
        self.assertEqual(resp['Content-Type'], 'text/csv; charset=utf-8')
        body = resp.content.decode('utf-8-sig')
        self.assertIn('Veg', body)
        self.assertIn('no nuts', body)
        self.assertNotIn('Gives a gift to', body)

    def test_members_cannot_download_csv(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse('groups:members_csv', args=[self.group.id])).status_code, 404)

    def test_owner_panel_only_for_superuser(self):
        self.client.force_login(self.admin)  # a group organiser is not the site owner
        self.assertEqual(self.client.get(reverse('groups:owner_panel')).status_code, 404)
        self.assertEqual(self.client.get(reverse('groups:owner_csv')).status_code, 404)

        owner = User.objects.create_superuser('owner', 'owner@example.com', 'pw-Passw0rd!')
        self.client.force_login(owner)
        page = self.client.get(reverse('groups:owner_panel'))
        self.assertContains(page, 'Office')
        self.assertContains(page, str(giftee_for(self.group, self.alice)))
        rows = self.client.get(reverse('groups:owner_csv')).content.decode('utf-8-sig').strip().splitlines()
        self.assertEqual(len(rows), 4)  # header + 3 members, each with who they gift

    def test_formula_like_names_are_neutralised(self):
        self.bob.first_name = '=HYPERLINK("x")'
        self.bob.save()
        self.client.force_login(self.admin)
        body = self.client.get(reverse('groups:members_csv', args=[self.group.id])).content.decode('utf-8-sig')
        self.assertIn("'=HYPERLINK", body)


class InviteVisibilityTests(TestCase):
    def test_only_organiser_sees_join_code_and_link(self):
        admin, member = make_users('iv', 2)
        group = Group.objects.create(name='Club', admin=admin, budget_limit=500,
                                     registration_deadline=timezone.now() + timedelta(days=2))
        group.members.add(admin, member)
        url = reverse('groups:group_detail', args=[group.id])
        self.client.force_login(member)
        page = self.client.get(url)
        self.assertNotContains(page, group.join_code)
        self.assertNotContains(page, 'Invite people')
        self.client.force_login(admin)
        self.assertContains(self.client.get(url), group.join_code)


class SimplePasswordAndLeaveTests(TestCase):
    def test_simple_password_allowed(self):
        self.client.post(reverse('accounts:register'), {
            'first_name': 'Kim', 'email': 'kim@example.com', 'food_preference': 'veg',
            'password1': '1234', 'password2': '1234'})
        self.assertTrue(User.objects.get(email='kim@example.com').check_password('1234'))

    def test_cannot_leave_after_signups_close_or_draw(self):
        admin, a, b = make_users('lv', 3)
        group = Group.objects.create(name='G', admin=admin, budget_limit=500,
                                     registration_deadline=timezone.now() + timedelta(days=1))
        group.members.add(admin, a, b)
        group.registration_deadline = timezone.now() - timedelta(minutes=1)
        group.save()
        self.client.force_login(a)
        self.client.post(reverse('groups:leave_group', args=[group.id]))
        self.assertIn(a, group.members.all())
        page = self.client.get(reverse('groups:group_detail', args=[group.id]))
        self.assertNotContains(page, 'Leave group')


class InviteLinkReliabilityTests(TestCase):
    """Invite links: clear reasons when you can't join, and no scary "CSRF failed" page."""

    def setUp(self):
        self.admin, self.alice = make_users('inv', 2)
        self.group = Group.objects.create(name='Office', admin=self.admin, budget_limit=500,
                                          registration_deadline=timezone.now() + timedelta(days=2))
        self.group.members.add(self.admin)
        self.link = reverse('join_link', args=[self.group.join_code])

    def test_closed_group_explains_why_to_logged_in_person(self):
        self.group.registration_deadline = timezone.now() - timedelta(minutes=1)
        self.group.save()
        self.client.force_login(self.alice)
        resp = self.client.get(self.link)
        self.assertContains(resp, 'Sign-ups for this group have closed.')
        self.assertNotContains(resp, 'Sign up and join')

    def test_full_group_explains_why(self):
        self.group.group_members_limit = 1
        self.group.save()
        resp = self.client.get(self.link)
        self.assertContains(resp, 'This group is full.')
        self.assertNotContains(resp, 'Sign up and join')

    def test_logged_in_person_opening_signup_or_login_goes_straight_on(self):
        self.client.force_login(self.alice)
        for name in ('accounts:register', 'accounts:login'):
            resp = self.client.get(reverse(name) + '?next=' + self.link)
            self.assertRedirects(resp, self.link, fetch_redirect_response=False)

    def test_stale_form_shows_friendly_page_not_django_403(self):
        csrf_client = self.client_class(enforce_csrf_checks=True)
        resp = csrf_client.post(reverse('accounts:login'), {
            'username': self.alice.email, 'password': 'pw-Passw0rd!', 'next': self.link,
        })
        self.assertEqual(resp.status_code, 403)
        self.assertContains(resp, 'This page expired', status_code=403)
        self.assertContains(resp, 'href="/accounts/login/?next=' + self.link, status_code=403)
        self.assertNotContains(resp, 'CSRF verification failed', status_code=403)

    def test_back_button_resubmit_after_login_just_continues(self):
        csrf_client = self.client_class(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        resp = csrf_client.post(reverse('accounts:login'), {'csrfmiddlewaretoken': 'stale', 'next': self.link})
        self.assertContains(resp, 'href="' + self.link + '"', status_code=403)
