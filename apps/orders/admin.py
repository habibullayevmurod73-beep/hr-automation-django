from django.contrib import admin
from .models import Order, Contract, JobDescription

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'order_type', 'order_date', 'employee', 'status', 'created_by', 'approved_by')
    list_filter = ('order_type', 'status', 'order_date')
    search_fields = ('order_number', 'employee__last_name', 'employee__first_name', 'basis')
    readonly_fields = ('created_at', 'updated_at', 'approved_at')

@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ('contract_number', 'contract_date', 'employee', 'contract_type', 'salary', 'vacation_days')
    list_filter = ('contract_type', 'contract_date')
    search_fields = ('contract_number', 'employee__last_name', 'employee__first_name')

@admin.register(JobDescription)
class JobDescriptionAdmin(admin.ModelAdmin):
    list_display = ('position', 'employee', 'is_acknowledged', 'acknowledged_at')
    list_filter = ('is_acknowledged', 'position')
    search_fields = ('position__title', 'employee__last_name', 'employee__first_name')
