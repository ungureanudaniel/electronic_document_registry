from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _
from .models import CustomUser, Profile


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ['username', 'email', 'is_approved', 'is_staff', 'is_superuser', 'job_title', 'avatar']
    search_fields = UserAdmin.search_fields + ('job_title',)
    # Add the custom `is_approved` field in the form view
    fieldsets = tuple(UserAdmin.fieldsets) + (
        (_('Profile Information'), {
            'fields': ('job_title', 'role', 'is_approved', 'is_person', 'avatar',)
        }),
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ['owner', 'institution_name', 'fiscal_code', 'created_at']
    search_fields = ['institution_name', 'fiscal_code']