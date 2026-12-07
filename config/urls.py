"""Asosiy URL konfiguratsiyasi."""

from django.contrib import admin
from django.urls import path, re_path, include
from django.contrib.auth.decorators import login_required
from django.views.static import serve
from django.conf import settings
from django.conf.urls.static import static

# Django admin sarlavhalari
admin.site.site_header = "HR Yordamchisi - Kadrlar Bo'limi"
admin.site.site_title = "HR Yordamchisi"
admin.site.index_title = "Kadrlar Tizimi Boshqaruv Paneli"

urlpatterns = [
    path('admin/', admin.site.urls),
    path('auth/', include('apps.accounts.urls')),
    path('xodimlar/', include('apps.employees.urls')),
    path('tuzilma/', include('apps.structure.urls')),
    path('buyruqlar/', include('apps.orders.urls')),
    path('', include('apps.core.urls')),
]

# Yuklangan va yaratilgan hujjatlar (shartnoma, buyruq, rasm) shaxsiy ma'lumot — faqat tizimga kirganlar ochishi mumkin
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', login_required(serve), {'document_root': settings.MEDIA_ROOT}),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
