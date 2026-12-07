from django.urls import path
from . import views

urlpatterns = [
    path('shtat-jadvali/', views.staff_schedule_view, name='staff_schedule'),
    path('shtat-jadvali/eksport-excel/', views.staff_schedule_export_excel_view, name='staff_schedule_export_excel'),
    path('shtat-jadvali/eksport-word/', views.staff_schedule_export_word_view, name='staff_schedule_export_word'),
    path('shtat-birliklari/eksport-excel/', views.staff_units_export_excel_view, name='staff_units_export_excel'),
    path('bolimlar/', views.department_list_view, name='department_list'),

    path('tozalash/', views.structure_reset_view, name='structure_reset'),

    path('bolim/qoshish/', views.department_create_view, name='department_create'),
    path('bolim/<int:pk>/tahrirlash/', views.department_update_view, name='department_update'),
    path('bolim/<int:pk>/ochirish/', views.department_delete_view, name='department_delete'),

    path('lavozim/qoshish/', views.position_create_view, name='position_create'),
    path('lavozim/<int:pk>/tahrirlash/', views.position_update_view, name='position_update'),
    path('lavozim/<int:pk>/ochirish/', views.position_delete_view, name='position_delete'),

    path('shtat-birligi/qoshish/', views.staff_unit_create_view, name='staff_unit_create'),
    path('shtat-birligi/<int:pk>/tahrirlash/', views.staff_unit_update_view, name='staff_unit_update'),
    path('shtat-birligi/<int:pk>/ochirish/', views.staff_unit_delete_view, name='staff_unit_delete'),
]
