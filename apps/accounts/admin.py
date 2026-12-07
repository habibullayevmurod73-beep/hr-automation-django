from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'role', 'is_staff', 'is_active')
    list_filter = ('role', 'is_staff', 'is_active', 'is_superuser')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone')
    ordering = ('username',)

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Kadrlar tizimi parametrlari', {'fields': ('role', 'phone', 'department_name')}),
    )

    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Kadrlar tizimi parametrlari', {'fields': ('role', 'phone', 'department_name')}),
    )
