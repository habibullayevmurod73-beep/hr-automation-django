from django.contrib import admin
from .models import Employee, Employment, DismissalReason

class EmploymentInline(admin.TabularInline):
    model = Employment
    extra = 0
    fields = ('position', 'department', 'salary', 'rate', 'contract_type', 'start_date', 'status')
    show_change_link = True

@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('tabel_number', 'full_name', 'phone', 'get_current_position', 'status', 'hire_date')
    list_filter = ('status', 'gender', 'education', 'hire_date')
    search_fields = ('last_name', 'first_name', 'middle_name', 'pinfl', 'passport_series_number', 'tabel_number', 'phone')
    readonly_fields = ('tabel_number', 'created_at', 'updated_at')
    inlines = [EmploymentInline]

    fieldsets = (
        ('Asosiy ma\'lumotlar', {
            'fields': ('tabel_number', 'last_name', 'first_name', 'middle_name', 'photo', 'gender', 'birth_date', 'birth_place', 'nationality', 'citizenship')
        }),
        ('Hujjatlar va identifikatsiya (Maxfiy)', {
            'fields': ('passport_series_number', 'passport_issue_date', 'passport_issued_by', 'pinfl', 'inn', 'inps')
        }),
        ('Aloqa va manzil', {
            'fields': ('phone', 'email', 'address_residential', 'address_registered')
        }),
        ('Ma\'lumot va oila', {
            'fields': ('education', 'institution', 'specialty', 'diploma_number', 'marital_status', 'children_count', 'military_status')
        }),
        ('Mehnat faoliyati va holat', {
            'fields': ('status', 'hire_date', 'dismissal_date', 'work_book_records')
        }),
    )

    def get_current_position(self, obj):
        curr = obj.current_employment
        return f"{curr.position.title} ({curr.department.short_name or curr.department.name})" if curr else "-"
    get_current_position.short_description = "Joriy lavozim"

@admin.register(Employment)
class EmploymentAdmin(admin.ModelAdmin):
    list_display = ('employee', 'position', 'department', 'salary', 'rate', 'contract_type', 'status', 'start_date')
    list_filter = ('status', 'contract_type', 'department')
    search_fields = ('employee__last_name', 'employee__first_name', 'position__title')

@admin.register(DismissalReason)
class DismissalReasonAdmin(admin.ModelAdmin):
    list_display = ('name', 'labor_code_article', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'labor_code_article')
