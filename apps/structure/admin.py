from django.contrib import admin
from .models import Department, Position, StaffUnit

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'short_name', 'parent', 'head', 'is_active', 'total_staff_display')
    list_filter = ('is_active',)
    search_fields = ('name', 'short_name')

    def total_staff_display(self, obj):
        return f"{obj.total_filled_count} / {obj.total_staff_count} band"
    total_staff_display.short_description = "Shtat (Band/Jami)"

@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ('title', 'department', 'category', 'base_salary', 'is_active')
    list_filter = ('department', 'is_active')
    search_fields = ('title', 'department__name')

@admin.register(StaffUnit)
class StaffUnitAdmin(admin.ModelAdmin):
    list_display = ('department', 'position', 'quantity', 'filled_quantity', 'vacant_quantity', 'salary', 'bonus', 'is_active')
    list_filter = ('department', 'is_active')
    search_fields = ('position__title', 'department__name')
    readonly_fields = ('filled_quantity', 'vacant_quantity')
