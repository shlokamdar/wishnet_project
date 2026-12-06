from django.urls import path

from . import views

app_name = 'groups'

urlpatterns = [
    path('create_group/', views.create_group, name='create_group'),
    path('join_group/', views.join_group, name='join_group'),
    path('group_detail/<int:group_id>/', views.group_detail, name='group_detail'),
    path('user-groups/', views.user_groups, name='user_groups'),
    path('group/<int:group_id>/leave/', views.leave_group, name='leave_group'),
    path('group/<int:group_id>/wishes/add/', views.add_wish, name='add_wish'),
    path('group/<int:group_id>/wishes/<int:wish_id>/delete/', views.delete_wish, name='delete_wish'),
    path('group/<int:group_id>/preferences/', views.save_preferences, name='save_preferences'),
    path('group/<int:group_id>/remove_member/', views.remove_member, name='remove_member'),
    path('group/<int:group_id>/close/', views.close_registration, name='close_registration'),
    path('group/<int:group_id>/reopen/', views.reopen_registration, name='reopen_registration'),
    path('group/<int:group_id>/remind/', views.send_reminders, name='send_reminders'),
    path('group/<int:group_id>/exclusions/add/', views.add_exclusion, name='add_exclusion'),
    path('group/<int:group_id>/exclusions/<int:exclusion_id>/delete/', views.delete_exclusion, name='delete_exclusion'),
    path('group/<int:group_id>/assign_secret_santa/', views.assign_secret_santa, name='assign_secret_santa'),
    path('group/<int:group_id>/reveal/', views.reveal_santas, name='reveal_santas'),
    path('gift/<int:assignment_id>/', views.gift_status, name='gift_status'),
    path('chat/<int:assignment_id>/', views.chat, name='chat'),
    path('chat/<int:assignment_id>/messages/', views.chat_messages, name='chat_messages'),
]
