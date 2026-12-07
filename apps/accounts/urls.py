"""Foydalanuvchilar va autentifikatsiya URL lari."""

from django.urls import path
from . import views
from . import crud_views

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),
    path('users/', views.users_list_view, name='users_list'),
    path('users/create/', views.user_create_view, name='user_create'),
    path('users/<int:pk>/tahrirlash/', crud_views.user_update_view, name='user_update'),
    path('users/<int:pk>/ochirish/', crud_views.user_delete_view, name='user_delete'),
]
