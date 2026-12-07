"""Rollar bo'yicha kirish huquqlarini tekshiruvchi dekoratorlar."""

from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied

def role_required(allowed_roles: list[str]):
    """Faqat ko'rsatilgan rollarga ruxsat berish."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            
            if request.user.is_superuser or request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            
            messages.error(request, "Ushbu sahifaga kirish uchun sizda yetarli ruxsat yo'q.")
            return redirect('dashboard')
        return _wrapped_view
    return decorator

def admin_required(view_func):
    """Faqat Administrator uchun."""
    return role_required(['ADMIN'])(view_func)

def hr_or_admin_required(view_func):
    """Kadrlar xodimi yoki Administrator uchun."""
    return role_required(['ADMIN', 'HR'])(view_func)

def director_or_admin_required(view_func):
    """Rahbar yoki Administrator uchun (tasdiqlashlar uchun)."""
    return role_required(['ADMIN', 'DIRECTOR'])(view_func)
