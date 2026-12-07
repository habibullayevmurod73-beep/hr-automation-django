"""Audit jurnali uchun joriy foydalanuvchi va IP manzilini tutuvchi middleware."""

import threading
from django.conf import settings

_thread_locals = threading.local()

def get_current_user():
    """Joriy so'rov yuborgan foydalanuvchini qaytarish."""
    return getattr(_thread_locals, 'user', None)

def get_current_ip():
    """Joriy so'rov yuborgan IP manzilni qaytarish."""
    return getattr(_thread_locals, 'ip', None)

class ScriptMiddleware:
    """Web sahifalarni (HTML) sozlamadagi yozuvga (lotin/kirill) keltiradi. /admin/ ga tegmaydi."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            if request.path.startswith(('/admin/', '/media/', '/static/')):
                return response
            if getattr(response, 'streaming', False) or 'text/html' not in response.get('Content-Type', ''):
                return response
            from apps.core.translit import convert_html, get_script_mode, protected_phrases
            mode = get_script_mode()
            content = response.content.decode(response.charset or 'utf-8')
            response.content = convert_html(content, mode, protected_phrases()).encode(response.charset or 'utf-8')
            if response.has_header('Content-Length'):
                response['Content-Length'] = str(len(response.content))
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Sahifani yozuvga keltirishda xatolik")
        return response


class AutoBackupMiddleware:
    """Kuniga bir marta (birinchi so'rovda) orqa fonda avtomatik zaxira nusxa oladi."""
    _last_check = 0.0
    _running = False

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, 'AUTO_BACKUP_ENABLED', True):
            import time
            now = time.time()
            cls = AutoBackupMiddleware
            if not cls._running and now - cls._last_check > 600:
                cls._last_check = now
                cls._running = True

                def job():
                    try:
                        from apps.core.backup import ensure_daily_backup
                        ensure_daily_backup()
                    finally:
                        AutoBackupMiddleware._running = False

                threading.Thread(target=job, daemon=True, name='hr-auto-backup').start()
        return self.get_response(request)


class CurrentUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _thread_locals.user = getattr(request, 'user', None)
        # IP manzilni aniqlash.
        # X-Forwarded-For klient tomonidan osongina soxtalashtirilishi mumkin,
        # shuning uchun faqat ishonchli reverse-proxy orqasida ishlaganda (TRUST_X_FORWARDED_FOR=True) hisobga olinadi.
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for and getattr(settings, 'TRUST_X_FORWARDED_FOR', False):
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = request.META.get('REMOTE_ADDR')
        _thread_locals.ip = ip

        response = self.get_response(request)
        return response
