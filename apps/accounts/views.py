"""Foydalanuvchilar va autentifikatsiya ko'rinishlari (views)."""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.core.cache import cache
from .models import User
from .forms import CustomLoginForm, UserProfileForm, UserCreateForm
from .decorators import admin_required
from apps.core.middleware import get_current_ip

LOGIN_ATTEMPT_LIMIT = 5
LOGIN_ATTEMPT_WINDOW = 300  # soniya (5 daqiqa)

def login_view(request):
    """Tizimga kirish sahifasi (bruteforce'ga qarshi urinishlar cheklovi bilan)."""
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip().lower()
        ip = get_current_ip() or 'unknown'
        cache_key = f"login_attempts:{ip}:{username}"
        attempts = cache.get(cache_key, 0)

        if attempts >= LOGIN_ATTEMPT_LIMIT:
            messages.error(request, "Juda ko'p muvaffaqiyatsiz urinish. Iltimos, 5 daqiqadan so'ng qaytadan urinib ko'ring.")
            return render(request, 'accounts/login.html', {'form': CustomLoginForm(request)})

        form = CustomLoginForm(request, data=request.POST)
        if form.is_valid():
            cache.delete(cache_key)
            user = form.get_user()
            login(request, user)
            messages.success(request, f"Xush kelibsiz, {user.first_name or user.username}!")
            next_url = request.GET.get('next', 'dashboard')
            return redirect(next_url)
        else:
            cache.set(cache_key, attempts + 1, LOGIN_ATTEMPT_WINDOW)
            messages.error(request, "Login yoki parol noto'g'ri kiritildi. Iltimos, qaytadan urinib ko'ring.")
    else:
        form = CustomLoginForm(request)

    return render(request, 'accounts/login.html', {'form': form})

def logout_view(request):
    """Tizimdan chiqish."""
    logout(request)
    messages.info(request, "Tizimdan muvaffaqiyatli chiqdingiz.")
    return redirect('login')

@login_required
def profile_view(request):
    """Foydalanuvchi profili va parolni o'zgartirish."""
    user = request.user
    profile_form = UserProfileForm(instance=user)
    password_form = PasswordChangeForm(user=user)

    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = UserProfileForm(request.POST, instance=user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Profil ma'lumotlari muvaffaqiyatli saqlandi!")
                return redirect('profile')
        elif 'change_password' in request.POST:
            password_form = PasswordChangeForm(user=user, data=request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Parolingiz muvaffaqiyatli yangilandi!")
                return redirect('profile')
            else:
                messages.error(request, "Parolni o'zgartirishda xatolik yuz berdi. Talablarga e'tibor bering.")

    return render(request, 'accounts/profile.html', {
        'profile_form': profile_form,
        'password_form': password_form,
    })

@admin_required
def users_list_view(request):
    """Foydalanuvchilar ro'yxati va rollar boshqaruvi (faqat Admin)."""
    users = User.objects.all().order_by('-date_joined')
    return render(request, 'accounts/users_list.html', {'users': users})

@admin_required
def user_create_view(request):
    """Yangi foydalanuvchi qo'shish (faqat Admin)."""
    if request.method == 'POST':
        form = UserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"Yangi foydalanuvchi muvaffaqiyatli yaratildi: {user.username}")
            return redirect('users_list')
    else:
        form = UserCreateForm()

    return render(request, 'accounts/user_form.html', {'form': form, 'title': "Yangi foydalanuvchi qo'shish"})
