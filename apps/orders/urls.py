from django.urls import path
from . import views
from . import crud_views

urlpatterns = [
    path('', views.order_list_view, name='order_list'),
    path('yangi/', views.order_issue_view, name='order_issue'),
    path('qoshish/', crud_views.order_create_view, name='order_create'),
    path('oylik-word/<int:year>/<int:month>/', views.order_month_word_view, name='order_month_word'),
    path('<int:pk>/', views.order_detail_view, name='order_detail'),
    path('<int:pk>/tahrirlash/', crud_views.order_update_view, name='order_update'),
    path('<int:pk>/ochirish/', crud_views.order_delete_view, name='order_delete'),
    path('<int:pk>/word-yaratish/', views.order_generate_docx_view, name='order_generate_docx'),
    path('<int:pk>/tasdiqlash/', views.order_approve_view, name='order_approve'),
    path('shartnomalar/', views.contract_list_view, name='contract_list'),
    path('shartnomalar/qoshish/', crud_views.contract_create_view, name='contract_create'),
    path('shartnomalar/<int:pk>/', views.contract_detail_view, name='contract_detail'),
    path('shartnomalar/<int:pk>/tahrirlash/', crud_views.contract_update_view, name='contract_update'),
    path('shartnomalar/<int:pk>/ochirish/', crud_views.contract_delete_view, name='contract_delete'),
    path('shartnomalar/<int:pk>/word-yaratish/', views.contract_generate_docx_view, name='contract_generate_docx'),
    path('lavozim-yoriqnomalari/', views.job_description_list_view, name='job_description_list'),
    path('lavozim-yoriqnomalari/qoshish/', crud_views.job_description_create_view, name='job_description_create'),
    path('lavozim-yoriqnomalari/<int:pk>/', views.job_description_detail_view, name='job_description_detail'),
    path('lavozim-yoriqnomalari/<int:pk>/tahrirlash/', crud_views.job_description_update_view, name='job_description_update'),
    path('lavozim-yoriqnomalari/<int:pk>/ochirish/', crud_views.job_description_delete_view, name='job_description_delete'),
    path('lavozim-yoriqnomalari/<int:pk>/word-yaratish/', views.job_description_generate_docx_view, name='job_description_generate_docx'),
]
