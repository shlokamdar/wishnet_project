from django.contrib import admin

from .models import Group, Profile


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'admin', 'budget_limit', 'created_at', 'drawn_at', 'join_code')
    list_filter = ('created_at', 'drawn_at')
    readonly_fields = ('join_code', 'created_at', 'updated_at', 'drawn_at')


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'pseudoname')
    search_fields = ('user__username', 'pseudoname')
    readonly_fields = ('user',)


# Assignment is deliberately not registered: who-gives-to-whom stays secret,
# even from people browsing the Django admin.
