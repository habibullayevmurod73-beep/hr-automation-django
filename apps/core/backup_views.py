"""Zaxira nusxa: hozir olish, yuklab olish va tiklash (faqat Administrator)."""

import re

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.accounts.decorators import admin_required
from . import backup

MAX_UPLOAD_MB = 2048


@admin_required
@require_POST
def backup_now_view(request):
    try:
        path = backup.create_backup('manual')
        messages.success(request, f"Zaxira nusxa tayyor: {path.name}")
    except backup.BackupError as e:
        messages.error(request, str(e))
    except Exception as e:
        messages.error(request, f"Zaxira olishda xatolik: {e}")
    return redirect('settings')


@admin_required
def backup_download_view(request, name):
    if not backup.NAME_RE.match(name):
        raise Http404
    path = backup.backup_dir() / name
    if not path.exists():
        raise Http404
    return FileResponse(open(path, 'rb'), as_attachment=True, filename=name)


@admin_required
@require_POST
def backup_restore_view(request):
    upload = request.FILES.get('backup_file')
    if request.POST.get('confirm', '').strip() != 'TIKLASH':
        messages.error(request, "Tiklash bajarilmadi: tasdiqlash uchun TIKLASH deb yozing.")
        return redirect('settings')
    if not upload or not upload.name.lower().endswith('.zip'):
        messages.error(request, "Zaxira .zip faylini tanlang.")
        return redirect('settings')
    if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
        messages.error(request, "Fayl juda katta.")
        return redirect('settings')
    try:
        result = backup.restore_backup(upload)
        counts = result['manifest'].get('counts', {})
        messages.success(
            request,
            f"Ma'lumotlar tiklandi (zaxira sanasi: {result['manifest'].get('created', '?')}; xodimlar: {counts.get('employees_employee', '?')}). "
            f"Avvalgi holat saqlandi: {result['safety_backup']}. Qayta kirishingiz kerak bo'lishi mumkin."
        )
    except backup.BackupError as e:
        messages.error(request, f"Tiklash bajarilmadi: {e}")
    except Exception as e:
        messages.error(request, f"Tiklashda kutilmagan xatolik: {e}")
    return redirect('settings')
