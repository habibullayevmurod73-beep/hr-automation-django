"""Buyruq, shartnoma va lavozim yo'riqnomasini qo'lda qo'shish / tahrirlash / o'chirish."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.accounts.decorators import hr_or_admin_required
from apps.core.crud import build_form, edit_object, delete_object
from .models import Order, Contract, JobDescription

NOTE_NO_EFFECT = ("Bu yerda saqlash xodim holatiga (lavozim, bo'shatish, ta'til) ta'sir QILMAYDI — "
                  "faqat yozuvni to'g'rilaydi. Xodim holatini o'zgartiruvchi yangi buyruq uchun «Buyruq chiqarish» dan foydalaning.")

OrderForm = build_form(
    Order, exclude=('created_by', 'approved_by', 'approved_at', 'extra_data', 'created_at', 'updated_at'),
    optional=('order_number',),
    help_texts={'order_number': "Bo'sh qoldirilsa va holat «Tasdiqlangan» bo'lsa — avtomatik raqam beriladi."},
)


@login_required
@hr_or_admin_required
def order_create_view(request):
    def on_save(obj, form):
        if not obj.created_by_id:
            obj.created_by = request.user

    return edit_object(
        request, OrderForm, None, title="Buyruqni qo'lda kiritish",
        subtitle="Oldingi (qog'ozdagi) buyruqlarni reyestrga qo'shish uchun.", note=NOTE_NO_EFFECT,
        cancel_url=reverse('order_list'), success_url=lambda o: reverse('order_detail', args=[o.pk]),
        success_msg="Buyruq №{obj.order_number} qo'shildi.", on_save=on_save,
        initial={'status': Order.Status.APPROVED},
    )


@login_required
@hr_or_admin_required
def order_update_view(request, pk):
    order = get_object_or_404(Order, pk=pk)
    return edit_object(
        request, OrderForm, order, title=f"Buyruqni tahrirlash: №{order.order_number or '—'}", note=NOTE_NO_EFFECT,
        cancel_url=reverse('order_detail', args=[order.pk]),
        success_url=lambda o: reverse('order_detail', args=[o.pk]),
        success_msg="Buyruq №{obj.order_number} saqlandi.",
    )


def _undo_options(order):
    """Buyruq turiga qarab: o'chirilganda uning ta'sirini ham qaytarish tanlovi."""
    emp = order.employee
    if not emp:
        return []
    if order.order_type == Order.OrderType.HIRE:
        other_hires = Order.objects.filter(employee=emp, order_type='HIRE').exclude(pk=order.pk).exists()
        return [{'name': 'undo_effect', 'checked': not other_hires,
                 'label': f"«{emp.full_name}» xodimini ham o'chirish",
                 'help': "Shu buyruq bilan qabul qilingan xodim, uning ish joyi, shartnomasi va yo'riqnomasi ham arxivlanadi "
                         "(xodimlar jamlanmasida ko'rinmaydi, ro'yxat nomeri qaytariladi). Faqat xato/sinov qabuli uchun."}]
    if order.order_type == Order.OrderType.DISMISSAL:
        return [{'name': 'undo_effect', 'checked': True,
                 'label': "Xodimni ishga qaytarish (bo'shatishni bekor qilish)",
                 'help': "Xodim holati «Faol»ga, oxirgi ish joyi esa «Faol»ga qaytariladi."}]
    return []


def _undo_effect(order, post):
    """order.delete() dan keyin chaqiriladi. Qaytarilgan ta'sir haqida xabar matnini qaytaradi."""
    from apps.orders.services import sync_leave_statuses
    from apps.employees.crud_views import _cascade_employee
    emp = order.employee
    if order.order_type == Order.OrderType.LEAVE:
        sync_leave_statuses()
        return None
    if not emp or not post.get('undo_effect'):
        return None
    if order.order_type == Order.OrderType.HIRE:
        counts = _cascade_employee(emp)
        emp.delete()
        return f"Xodim «{emp.full_name}» va unga bog'liq yozuvlar arxivlandi."
    if order.order_type == Order.OrderType.DISMISSAL:
        from apps.employees.models import Employee
        Employee.all_objects.filter(pk=emp.pk).update(status='ACTIVE', dismissal_date=None)
        last = emp.employments.filter(status='TERMINATED', end_date=order.end_date or order.order_date).order_by('-start_date').first()
        if last:
            last.status = 'ACTIVE'
            last.end_date = None
            last.save(update_fields=['status', 'end_date'])
        return f"«{emp.full_name}» ishga qaytarildi."
    return None


@login_required
@hr_or_admin_required
def order_delete_view(request, pk):
    order = get_object_or_404(Order, pk=pk)
    return delete_object(
        request, order, label=f"Buyruq №{order.order_number or '—'} ({order.get_order_type_display()})",
        cancel_url=reverse('order_detail', args=[order.pk]), success_url=reverse('order_list'),
        details=[f"Sana: {order.order_date:%d.%m.%Y}", f"Xodim: {order.employee.full_name if order.employee else '—'}",
                 "Buyruq raqami bo'shaydi va keyingi buyruqqa beriladi."],
        options=_undo_options(order), after=_undo_effect,
    )


# ---------------------------------------------------------------- shartnoma
ContractForm = build_form(Contract, exclude=('created_at', 'updated_at'))


@login_required
@hr_or_admin_required
def contract_create_view(request):
    return edit_object(
        request, ContractForm, None, title="Mehnat shartnomasini qo'lda kiritish",
        note="Oldingi shartnomalarni reyestrga qo'shish uchun. Shartnoma xodimning mehnat munosabatiga (ish joyiga) bog'lanadi; "
             "bitta ish joyiga bitta shartnoma.",
        cancel_url=reverse('contract_list'), success_url=lambda o: reverse('contract_detail', args=[o.pk]),
        success_msg="Shartnoma №{obj.contract_number} qo'shildi.",
    )


@login_required
@hr_or_admin_required
def contract_update_view(request, pk):
    c = get_object_or_404(Contract, pk=pk)
    return edit_object(
        request, ContractForm, c, title=f"Shartnomani tahrirlash: №{c.contract_number}",
        cancel_url=reverse('contract_detail', args=[c.pk]),
        success_url=lambda o: reverse('contract_detail', args=[o.pk]),
        success_msg="Shartnoma №{obj.contract_number} saqlandi.",
    )


@login_required
@hr_or_admin_required
def contract_delete_view(request, pk):
    c = get_object_or_404(Contract, pk=pk)
    return delete_object(
        request, c, label=f"Shartnoma №{c.contract_number} — {c.employee.full_name}",
        cancel_url=reverse('contract_detail', args=[c.pk]), success_url=reverse('contract_list'),
    )


# ---------------------------------------------------------------- lavozim yo'riqnomasi
JobDescriptionForm = build_form(JobDescription, exclude=('created_at', 'updated_at'))


@login_required
@hr_or_admin_required
def job_description_create_view(request):
    return edit_object(
        request, JobDescriptionForm, None, title="Lavozim yo'riqnomasini qo'lda kiritish",
        cancel_url=reverse('job_description_list'), success_url=lambda o: reverse('job_description_detail', args=[o.pk]),
        success_msg="Yo'riqnoma qo'shildi.",
    )


@login_required
@hr_or_admin_required
def job_description_update_view(request, pk):
    jd = get_object_or_404(JobDescription, pk=pk)
    return edit_object(
        request, JobDescriptionForm, jd, title=f"Yo'riqnomani tahrirlash: {jd.employee.full_name}",
        cancel_url=reverse('job_description_detail', args=[jd.pk]),
        success_url=lambda o: reverse('job_description_detail', args=[o.pk]),
        success_msg="Yo'riqnoma saqlandi.",
    )


@login_required
@hr_or_admin_required
def job_description_delete_view(request, pk):
    jd = get_object_or_404(JobDescription, pk=pk)
    return delete_object(
        request, jd, label=f"Yo'riqnoma — {jd.employee.full_name} ({jd.position.title})",
        cancel_url=reverse('job_description_detail', args=[jd.pk]), success_url=reverse('job_description_list'),
    )
