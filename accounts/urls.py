from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from . import views
from django.conf import settings
from django.conf.urls.static import static

app_name = 'accounts'

urlpatterns = [
    path('', views.index, name='index'),
    path('register/', views.register, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.custom_logout, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),  # Ensure the trailing slash is present
    path('view_profile/<int:user_id>/', views.view_profile, name='view_profile'),
    path('edit-profile/', views.edit_profile, name='edit_profile'),
    # One-time link (made with `manage.py password_link <email>`) to choose a password in the browser.
    path('set-password/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/set_password.html',
        success_url=reverse_lazy('accounts:set_password_done'),
    ), name='set_password'),
    path('change-password/', auth_views.PasswordChangeView.as_view(
        template_name='accounts/change_password.html',
        success_url=reverse_lazy('accounts:set_password_done'),
    ), name='change_password'),
    path('set-password/done/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/set_password_done.html',
    ), name='set_password_done'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
