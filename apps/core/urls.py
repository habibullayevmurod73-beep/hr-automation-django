"""Tizim boshqaruv paneli va audit URL lari."""

from django.urls import path
from . import views
from . import crud_views
from . import backup_views

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('audit-log/', views.audit_log_view, name='audit_log'),
    path('hujjat-shablonlari/', views.template_list_view, name='template_list'),
    path('hujjat-shablonlari/namunaviy/<str:template_type>/', views.download_sample_template, name='download_sample_template'),
    path('sozlamalar/', views.settings_view, name='settings'),
    path('sozlamalar/zaxira/olish/', backup_views.backup_now_view, name='backup_now'),
    path('sozlamalar/zaxira/yuklab-olish/<str:name>/', backup_views.backup_download_view, name='backup_download'),
    path('sozlamalar/zaxira/tiklash/', backup_views.backup_restore_view, name='backup_restore'),
    path('hujjat-shablonlari/<int:pk>/tahrirlash/', crud_views.template_update_view, name='template_update'),
    path('hujjat-shablonlari/<int:pk>/ochirish/', crud_views.template_delete_view, name='template_delete'),
]
