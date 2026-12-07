"""Foydalanuvchini tahrirlash / o'chirish (faqat Administrator)."""

from django import forms
from django.contrib import messages
from django.contrib.auth.password_validation import validate_password
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from apps.core.crud import build_form, edit_object, delete_object
from .decorators import admin_required
from .models import User

_Base = build_form(User, fields=['username', 'first_name', 'last_name', 'email', 'phone',
                                 'department_name', 'role', 'is_active'])


class UserEditForm(_Base):
    new_password = forms.CharField(
        label="Yangi parol", required=False, widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
        help_text="Bo'sh qoldirilsa — parol o'zgarmaydi.")

    def clean_new_password(self):
        pw = self.cleaned_data.get('new_password')
        if pw:
            validate_password(pw, self.instance)
        return pw


def _last_admin(user):
    return user.role == User.Role.ADMIN and not User.objects.filter(
        role=User.Role.ADMIN, is_active=True).exclude(pk=user.pk).exists()


@admin_required
def user_update_view(request, pk):
    target = get_object_or_404(User, pk=pk)

    def on_save(obj, form):
        pw = form.cleaned_data.get('new_password')
        if pw:
            obj.set_password(pw)

    # o'zini yoki oxirgi administratorni ishdan chiqarishning oldini olish
    if request.method == 'POST':
        posted_role, posted_active = request.POST.get('role'), request.POST.get('is_active')
        if target.pk == request.user.pk and (posted_role != User.Role.ADMIN or not posted_active):
            messages.error(request, "O'zingizning administratorlik huquqingizni yoki faolligingizni o'chira olmaysiz.")
            return redirect('user_update', pk=target.pk)
        if _last_admin(target) and (posted_role != User.Role.ADMIN or not posted_active):
            messages.error(request, "Oxirgi faol administratorni o'zgartirib bo'lmaydi.")
            return redirect('user_update', pk=target.pk)

    return edit_object(
        request, UserEditForm, target, title=f"Foydalanuvchini tahrirlash: {target.username}",
        cancel_url=reverse('users_list'), success_url=reverse('users_list'),
        success_msg="Foydalanuvchi «{obj.username}» saqlandi.", on_save=on_save,
    )


@admin_required
def user_delete_view(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        messages.error(request, "O'zingizni o'chira olmaysiz.")
        return redirect('users_list')
    if _last_admin(target):
        messages.error(request, "Oxirgi faol administratorni o'chirib bo'lmaydi.")
        return redirect('users_list')
    return delete_object(
        request, target, label=target.username, cancel_url=reverse('users_list'), success_url=reverse('users_list'),
        details=["Foydalanuvchi butunlay o'chiriladi (u yaratgan buyruqlar saqlanib qoladi).",
                 "Vaqtincha to'xtatish uchun o'chirmasdan «Faol» belgisini olib tashlang."],
        hard=True,
    )
