"""Umumiy qo'shish / tahrirlash / o'chirish (CRUD) yordamchilari.

Barcha ma'lumot turlari (xodim, mehnat munosabati, buyruq, shartnoma, yo'riqnoma, shablon, foydalanuvchi)
bir xil sahifa shablonlaridan (templates/crud/) foydalanadi. O'chirish — arxivlash (soft delete): yozuv
ro'yxatlardan yo'qoladi, lekin bazada saqlanadi va Admin paneldan qayta tiklash mumkin."""

from django import forms
from django.contrib import messages
from django.forms import modelform_factory
from django.shortcuts import redirect, render

SERVICE_FIELDS = ('is_deleted', 'deleted_at')


def build_form(model, fields=None, exclude=(), optional=(), help_texts=None):
    """Bootstrap uslubidagi ModelForm sinfini yaratadi."""
    kwargs = {'fields': fields} if fields is not None else {'exclude': tuple(exclude) + SERVICE_FIELDS}
    Base = modelform_factory(model, **kwargs)
    extra_help = help_texts or {}

    class StyledForm(Base):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            for name, field in self.fields.items():
                if isinstance(field, forms.DateField):
                    field.widget = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
                widget = field.widget
                css = 'form-check-input' if isinstance(widget, forms.CheckboxInput) else (
                    'form-select' if isinstance(widget, (forms.Select, forms.SelectMultiple)) else 'form-control')
                widget.attrs['class'] = (widget.attrs.get('class', '') + ' ' + css).strip()
                if isinstance(widget, forms.Textarea):
                    widget.attrs.setdefault('rows', 3)
                if name in optional:
                    field.required = False
                if name in extra_help:
                    field.help_text = extra_help[name]

    return StyledForm


def edit_object(request, form_class, instance=None, *, title, cancel_url, success_url, success_msg,
                subtitle='', note='', on_save=None, initial=None):
    """Bitta obyektni qo'shish (instance=None) yoki tahrirlash sahifasi."""
    if request.method == 'POST':
        form = form_class(request.POST, request.FILES, instance=instance, initial=initial)
        if form.is_valid():
            obj = form.save(commit=False)
            if on_save:
                on_save(obj, form)
            obj.save()
            form.save_m2m()
            messages.success(request, success_msg.format(obj=obj))
            return redirect(success_url(obj) if callable(success_url) else success_url)
    else:
        form = form_class(instance=instance, initial=initial)
    return render(request, 'crud/form.html', {
        'form': form, 'title': title, 'subtitle': subtitle, 'note': note,
        'cancel_url': cancel_url, 'is_new': instance is None or instance.pk is None,
    })


def delete_object(request, obj, *, label, cancel_url, success_url, details=(), cascade=None, hard=False,
                  options=(), after=None):
    # hard=True — obyekt arxivlanmaydi, butunlay o'chiriladi (tasdiqlash sahifasida shunday ko'rsatiladi)
    """O'chirishni tasdiqlash sahifasi. POST bo'lsa — arxivlaydi (hard=True bo'lsa butunlay o'chiradi)."""
    if request.method == 'POST':
        counts = cascade(obj) if cascade else {}
        obj.delete()   # BaseModel bo'lsa — arxivlash; aks holda (masalan, User) — butunlay o'chirish
        if after:
            note = after(obj, request.POST)
            if note:
                messages.info(request, note)
        extra = ''
        if counts and any(counts.values()):
            extra = ' Bog‘liq yozuvlar ham arxivlandi: ' + ', '.join(f'{k} — {v} ta' for k, v in counts.items() if v) + '.'
        messages.success(request, f"«{label}» o‘chirildi.{extra}")
        return redirect(success_url)
    return render(request, 'crud/confirm_delete.html', {
        'label': label, 'details': details, 'cancel_url': cancel_url, 'hard': hard, 'options': options,
        'warning': 'Bog‘liq yozuvlar ham arxivlanadi.' if cascade else '',
    })
