"""Xodim va mehnat munosabatini qo'shish / tahrirlash / o'chirish."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.accounts.decorators import hr_or_admin_required
from apps.core.crud import build_form, edit_object, delete_object
from apps.orders.models import Contract
from .models import Employee, Employment

EmployeeForm = build_form(
    Employee,
    exclude=('created_at', 'updated_at'),
    optional=('tabel_number', 'registry_number', 'passport_series_number', 'pinfl', 'birth_date',
              'address_residential', 'phone'),
    help_texts={
        'tabel_number': "Bo'sh qoldirilsa avtomatik beriladi (TAB-0001).",
        'registry_number': "Buyruqlardagi ketma-ket «Ro'yxat nomeri». Takrorlanmasligi kerak.",
    },
)


@login_required
@hr_or_admin_required
def employee_create_view(request):
    return edit_object(
        request, EmployeeForm, None,
        title="Xodimni qo'lda qo'shish",
        subtitle="Buyruq va shartnomasiz, faqat xodim ma'lumotini qo'shish (masalan, oldingi xodimlar uchun).",
        note="Ish joyi (lavozim) va hujjatlarni keyin xodim kartochkasidan qo'shasiz. Yangi xodimni buyruq bilan rasmiylashtirish uchun «Yangi xodim qabul qilish» tugmasidan foydalaning.",
        cancel_url=reverse('employee_list'),
        success_url=lambda o: reverse('employee_detail', args=[o.pk]),
        success_msg="Xodim «{obj}» qo'shildi.",
    )


@login_required
@hr_or_admin_required
def employee_update_view(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    return edit_object(
        request, EmployeeForm, emp,
        title=f"Xodimni tahrirlash: {emp.full_name}",
        cancel_url=reverse('employee_detail', args=[emp.pk]),
        success_url=lambda o: reverse('employee_detail', args=[o.pk]),
        success_msg="«{obj}» ma'lumotlari saqlandi.",
    )


def _release_registry_number(emp):
    """O'chirilgan xodimning Ro'yxat nomerini bo'shatadi; agar u eng oxirgi berilgan raqam bo'lsa,
    hisoblagich ham bitta orqaga qaytariladi (shunda keyingi xodim shu raqamni oladi)."""
    from apps.core.models import CompanySettings
    number = emp.registry_number
    if not number:
        return
    Employee.all_objects.filter(pk=emp.pk).update(registry_number=None)
    cs = CompanySettings.get_settings()
    if cs.next_registry_number == number + 1:
        cs.next_registry_number = number
        cs.save(update_fields=['next_registry_number'])


def _cascade_employee(emp):
    _release_registry_number(emp)
    counts = {}
    for label, qs in (("mehnat munosabati", emp.employments.all()), ("shartnoma", emp.contracts.all()),
                      ("yo'riqnoma", emp.job_descriptions.all()), ("buyruq", emp.orders.all())):
        items = list(qs)
        for it in items:
            it.delete()
        counts[label] = len(items)
    return counts


@login_required
@hr_or_admin_required
def employee_delete_view(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    return delete_object(
        request, emp, label=emp.full_name, cancel_url=reverse('employee_detail', args=[emp.pk]),
        success_url=reverse('employee_list'), cascade=_cascade_employee,
        details=[f"{emp.employments.count()} ta mehnat munosabati, {emp.contracts.count()} ta shartnoma, "
                 f"{emp.job_descriptions.count()} ta yo'riqnoma, {emp.orders.count()} ta buyruq bog'langan."],
    )


# ---------------------------------------------------------------- mehnat munosabati
EmploymentForm = build_form(
    Employment, exclude=('employee', 'position', 'department', 'created_at', 'updated_at'),
    help_texts={'staff_unit': "Lavozim va bo'lim shtat birligidan avtomatik olinadi."},
)


def _fill_from_unit(obj, form):
    obj.position = obj.staff_unit.position
    obj.department = obj.staff_unit.department


@login_required
@hr_or_admin_required
def employment_create_view(request, employee_id):
    emp = get_object_or_404(Employee, pk=employee_id)

    def on_save(obj, form):
        obj.employee = emp
        _fill_from_unit(obj, form)

    return edit_object(
        request, EmploymentForm, None, title=f"Ish joyi qo'shish: {emp.full_name}",
        cancel_url=reverse('employee_detail', args=[emp.pk]),
        success_url=reverse('employee_detail', args=[emp.pk]),
        success_msg="Mehnat munosabati qo'shildi.", on_save=on_save,
        initial={'start_date': emp.hire_date},
    )


@login_required
@hr_or_admin_required
def employment_update_view(request, pk):
    emp_obj = get_object_or_404(Employment, pk=pk)
    return edit_object(
        request, EmploymentForm, emp_obj, title=f"Ish joyini tahrirlash: {emp_obj.employee.full_name}",
        cancel_url=reverse('employee_detail', args=[emp_obj.employee_id]),
        success_url=reverse('employee_detail', args=[emp_obj.employee_id]),
        success_msg="Mehnat munosabati saqlandi.", on_save=_fill_from_unit,
    )


@login_required
@hr_or_admin_required
def employment_delete_view(request, pk):
    emp_obj = get_object_or_404(Employment, pk=pk)
    return delete_object(
        request, emp_obj, label=f"{emp_obj.employee.full_name} — {emp_obj.position.title}",
        cancel_url=reverse('employee_detail', args=[emp_obj.employee_id]),
        success_url=reverse('employee_detail', args=[emp_obj.employee_id]),
        details=["Bog'langan shartnoma va yo'riqnomalar ham arxivlanadi."],
        cascade=lambda o: {"shartnoma": _soft(Contract.objects.filter(employment=o)),
                           "yo'riqnoma": _soft(o.job_descriptions.all())},
    )


def _soft(qs):
    items = list(qs.all() if hasattr(qs, 'all') else qs)
    for it in items:
        it.delete()
    return len(items)
