"""Hujjat shablonlarini tahrirlash / o'chirish."""

from django import forms
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.accounts.decorators import hr_or_admin_required
from .crud import build_form, edit_object, delete_object
from .models import DocumentTemplate
from .views import _is_valid_docx

_BaseTemplateForm = build_form(
    DocumentTemplate, fields=['name', 'template_type', 'position', 'file', 'version', 'is_active', 'description'],
    help_texts={
        'file': "Yangi .docx yuklasangiz, eskisi almashtiriladi. Bo'sh qoldirilsa — joriy fayl qoladi.",
        'is_active': "Faol bo'lganda shu tur (va lavozim) uchun boshqa shablonlar avtomatik faolsizlantiriladi.",
    },
)


class TemplateEditForm(_BaseTemplateForm):
    def clean_file(self):
        f = self.cleaned_data.get('file')
        if f and hasattr(f, 'name') and not getattr(f, '_committed', True):
            if not f.name.lower().endswith('.docx') or not _is_valid_docx(f):
                raise forms.ValidationError("Faqat haqiqiy Word (.docx) fayl qabul qilinadi.")
        return f


def _deactivate_others(obj, form):
    if obj.is_active:
        DocumentTemplate.objects.filter(
            template_type=obj.template_type, position=obj.position, is_active=True
        ).exclude(pk=obj.pk).update(is_active=False)


@login_required
@hr_or_admin_required
def template_update_view(request, pk):
    tmpl = get_object_or_404(DocumentTemplate, pk=pk)
    return edit_object(
        request, TemplateEditForm, tmpl, title=f"Shablonni tahrirlash: {tmpl.name}",
        cancel_url=reverse('template_list'), success_url=reverse('template_list'),
        success_msg="Shablon «{obj.name}» saqlandi.", on_save=_deactivate_others,
    )


@login_required
@hr_or_admin_required
def template_delete_view(request, pk):
    tmpl = get_object_or_404(DocumentTemplate, pk=pk)
    return delete_object(
        request, tmpl, label=tmpl.name, cancel_url=reverse('template_list'), success_url=reverse('template_list'),
        details=[f"Turi: {tmpl.get_template_type_display()}", f"Lavozim: {tmpl.position.title if tmpl.position else 'umumiy'}"],
    )
