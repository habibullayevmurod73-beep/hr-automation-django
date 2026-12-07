from django.urls import path
from . import views
from . import crud_views

urlpatterns = [
    path('', views.employee_list_view, name='employee_list'),
    path('eksport-excel/', views.employee_export_excel_view, name='employee_export_excel'),
    path('import-excel/', views.employee_import_view, name='employee_import'),
    path('import-shablon/', views.employee_import_template_view, name='employee_import_template'),
    path('qabul-qilish/', views.employee_hire_wizard_view, name='employee_hire_wizard'),
    path('guruh-qabul-qilish/', views.employee_group_hire_wizard_view, name='employee_group_hire_wizard'),
    path('qabul-qilish/muvaffaqiyatli/<int:employee_id>/', views.employee_hire_success_view, name='employee_hire_success'),
    path('bostatish-asoslari/', views.dismissal_reason_list_view, name='dismissal_reason_list'),
    path('bostatish-asoslari/<int:pk>/tahrirlash/', views.dismissal_reason_update_view, name='dismissal_reason_update'),
    path('bostatish-asoslari/<int:pk>/ochirish/', views.dismissal_reason_delete_view, name='dismissal_reason_delete'),
    path('qoshish/', crud_views.employee_create_view, name='employee_create'),
    path('<int:pk>/', views.employee_detail_view, name='employee_detail'),
    path('<int:pk>/tahrirlash/', crud_views.employee_update_view, name='employee_update'),
    path('<int:pk>/ochirish/', crud_views.employee_delete_view, name='employee_delete'),
    path('<int:employee_id>/ish-joyi/qoshish/', crud_views.employment_create_view, name='employment_create'),
    path('ish-joyi/<int:pk>/tahrirlash/', crud_views.employment_update_view, name='employment_update'),
    path('ish-joyi/<int:pk>/ochirish/', crud_views.employment_delete_view, name='employment_delete'),
]
