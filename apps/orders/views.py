"""Buyruqlar reyestri ko'rinishlari."""

import logging
from django.http import Http404
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from .models import Order, Contract, JobDescription
from .services import (generate_order_docx, generate_group_order_docx, generate_contract_docx,
                       generate_job_description_docx, apply_order_effects)
from apps.accounts.decorators import hr_or_admin_required

from apps.core.utils import UZBEK_MONTHS

logger = logging.getLogger(__name__)

@login_required
def order_list_view(request):
    """Buyruqlar reyestri: har oylik alohida guruhlash, filtr va qidiruv."""
    qs = Order.objects.select_related('employee', 'created_by').order_by('-order_date', '-id')

    # Yil va Oy filtri
    selected_year = request.GET.get('year', '')
    selected_month = request.GET.get('month', '')
    
    if selected_year and selected_year.isdigit():
        qs = qs.filter(order_date__year=int(selected_year))
    if selected_month and selected_month.isdigit():
        qs = qs.filter(order_date__month=int(selected_month))

    # Buyruq turi filtri
    order_type = request.GET.get('type', '')
    if order_type:
        qs = qs.filter(order_type=order_type)

    # Holati filtri
    status = request.GET.get('status', '')
    if status:
        qs = qs.filter(status=status)

    # Qidiruv
    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(order_number__icontains=q) |
            Q(employee__last_name__icontains=q) |
            Q(employee__first_name__icontains=q) |
            Q(basis__icontains=q)
        )

    # Mavjud barcha oylar ro'yxati (navigatsiya uchun)
    all_order_dates = Order.objects.dates('order_date', 'month', order='DESC')
    months_list = []
    for dt in all_order_dates:
        m_name = UZBEK_MONTHS.get(dt.month, '').capitalize()
        months_list.append({
            'year': dt.year,
            'month': dt.month,
            'label': f"{dt.year}-yil {m_name}",
            'count': Order.objects.filter(order_date__year=dt.year, order_date__month=dt.month).count()
        })

    # Oylar bo'yicha guruhlangan buyruqlar (Monthly grouping)
    monthly_groups = []
    # Agar qidiruv yoki alohida oy tanlanmagan bo'lsa, oylar bo'yicha guruhlaymiz
    grouped_dates = qs.dates('order_date', 'month', order='DESC')
    for d in grouped_dates:
        m_orders = list(qs.filter(order_date__year=d.year, order_date__month=d.month))
        m_name = UZBEK_MONTHS.get(d.month, '').capitalize()
        monthly_groups.append({
            'year': d.year,
            'month': d.month,
            'title': f"{d.year}-yil {m_name} oyi buyruqlari",
            'orders': m_orders,
            'count': len(m_orders),
        })

    view_mode = request.GET.get('view', 'folders') # 'folders' (oyma-oy papka) yoki 'table' (yagona jadval)

    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'orders/order_list.html', {
        'page_obj': page_obj,
        'monthly_groups': monthly_groups,
        'months_list': months_list,
        'search_query': q,
        'selected_type': order_type,
        'selected_status': status,
        'selected_year': selected_year,
        'selected_month': selected_month,
        'view_mode': view_mode,
        'total_count': qs.count(),
        'order_types': Order.OrderType.choices,
        'status_choices': Order.Status.choices,
    })

@login_required
def order_detail_view(request, pk):
    """Buyruq tafsilotlari."""
    order = get_object_or_404(Order, pk=pk)
    from apps.orders.services import get_order_context, _standard_item, _build_order_body_text
    try:
        item = _standard_item(get_order_context(order))
        preview = f"{item['fio']}{item['body']}\n" + "\n".join(item['lines'])
    except Exception:
        preview = ""
    siblings = Order.objects.filter(order_number=order.order_number, order_type=order.order_type, order_date=order.order_date) \
        .exclude(pk=order.pk).exclude(order_number='').select_related('employee')
    return render(request, 'orders/order_detail.html', {'order': order, 'preview': preview, 'siblings': siblings})

@login_required
def order_month_word_view(request, year, month):
    """Oy davomida chiqarilgan barcha buyruqlar — bitta Word faylda."""
    from django.http import HttpResponse
    from apps.orders.services import build_monthly_orders_docx
    if not 1 <= month <= 12:
        raise Http404
    data = build_monthly_orders_docx(year, month)
    if data is None:
        messages.info(request, "Bu oyda tasdiqlangan buyruqlar yo'q.")
        return redirect('order_list')
    resp = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    resp['Content-Disposition'] = f'attachment; filename="Buyruqlar_{year}_{month:02d}.docx"'
    return resp


@login_required
@hr_or_admin_required
def order_generate_docx_view(request, pk):
    """Buyruq uchun Word faylini shakllantirish."""
    order = get_object_or_404(Order, pk=pk)
    try:
        group = list(Order.objects.filter(order_number=order.order_number, order_type=order.order_type,
                                          order_date=order.order_date).exclude(order_number='').order_by('id'))
        if len(group) > 1:
            generate_group_order_docx(group)       # bir raqamli bir nechta xodim — bitta umumiy hujjat
        else:
            generate_order_docx(order)
        messages.success(request, f"Buyruq № {order.order_number or order.pk} uchun Word fayli muvaffaqiyatli shakllantirildi!")
    except Exception as e:
        logger.exception("Buyruq #%s uchun Word faylini yaratishda xatolik", order.pk)
        messages.error(request, f"Word faylini yaratishda xatolik yuz berdi: {str(e)}")
    return redirect('order_detail', pk=order.pk)

@login_required
@hr_or_admin_required
def order_approve_view(request, pk):
    """Buyruqni tasdiqlash va kadrlar o'zgarishlarini kuchga kiritish."""
    order = get_object_or_404(Order, pk=pk)

    if order.status == Order.Status.APPROVED:
        messages.info(request, "Ushbu buyruq allaqachon tasdiqlangan.")
        return redirect('order_detail', pk=order.pk)

    try:
        # Buyruq turiga qarab xodim va shtat o'zgarishlarini kuchga kiritish
        apply_order_effects(order)

        # Buyruq holatini tasdiqlash
        order.status = Order.Status.APPROVED
        order.approved_by = request.user
        if not order.order_number:
            order.order_number = Order.generate_next_number(order.order_type, order.order_date.year)
        order.save()

        # Word faylni generatsiya qilish
        generate_order_docx(order)

        messages.success(request, f"Buyruq № {order.order_number} muvaffaqiyatli tasdiqlandi va kuchga kirdi!")
    except Exception as e:
        logger.exception("Buyruq #%s tasdiqlashda xatolik", order.pk)
        messages.error(request, f"Buyruqni tasdiqlashda xatolik: {str(e)}")

    return redirect('order_detail', pk=order.pk)


@login_required
@hr_or_admin_required
def order_issue_view(request):
    """Yangi buyruq chiqarish: ishdan bo'shatish, mehnat ta'tiliga chiqarish,
    boshqa lavozimga o'tkazish, maosh (stavka) o'zgartirish.
    Buyruq darhol tasdiqlangan holda yaratiladi va tegishli kadr o'zgarishi
    (xodim holati, mehnat munosabati) shu zahoti kuchga kiradi."""
    import datetime
    from decimal import Decimal, InvalidOperation
    from django.db import transaction
    from apps.employees.models import Employee, DismissalReason
    from apps.structure.models import StaffUnit

    ISSUABLE_TYPES = {
        Order.OrderType.DISMISSAL,
        Order.OrderType.LEAVE,
        Order.OrderType.TRANSFER,
        Order.OrderType.SALARY_CHANGE,
    }

    if request.method == 'POST':
        order_type = request.POST.get('order_type')
        order_date_str = request.POST.get('order_date')
        basis = request.POST.get('basis', '').strip()
        force_unpaid = order_type == 'LEAVE_UNPAID'          # «Ish haqi saqlanmagan holda ta'til» — alohida tanlov
        if force_unpaid:
            order_type = Order.OrderType.LEAVE

        if order_type not in ISSUABLE_TYPES:
            messages.error(request, "Noto'g'ri buyruq turi tanlandi.")
            return redirect('order_issue')

        employee_ids = list(dict.fromkeys(i for i in request.POST.getlist('employee') if i))
        employees = [get_object_or_404(Employee, pk=i) for i in employee_ids]
        if not employees:
            messages.error(request, "Kamida bitta xodimni tanlang.")
            return redirect('order_issue')
        if len(employees) > 1 and order_type not in (Order.OrderType.DISMISSAL, Order.OrderType.LEAVE):
            messages.error(request, "Bitta buyruqqa bir nechta xodim faqat ishdan bo'shatish va mehnat ta'tili uchun qo'shiladi. "
                                    "Boshqa turlar uchun xodimlarni alohida tanlang.")
            return redirect('order_issue')

        try:
            order_date = datetime.datetime.strptime(order_date_str, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            messages.error(request, "Buyruq sanasi noto'g'ri kiritildi.")
            return redirect('order_issue')

        start_date = None
        end_date = None
        shared_extra = {}          # barcha xodimlar uchun umumiy parametrlar
        manual_comp = ''
        new_unit = None

        if order_type == Order.OrderType.DISMISSAL:
            end_date_str = request.POST.get('dismissal_date')
            end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else order_date
            manual_comp = request.POST.get('compensation_text', '').strip() if len(employees) == 1 else ''
            reason_id = request.POST.get('dismissal_reason')
            if reason_id == 'OTHER':
                import re as _re
                name = request.POST.get('other_reason_name', '').strip()
                article = request.POST.get('other_reason_article', '').strip()
                if not name or name.lower() in ('boshqa', 'boshqa sabab'):
                    messages.error(request, "Boshqa sababni aniq matn bilan yozing (masalan: «Xodimning sog'lig'i holati bo'yicha»).")
                    return redirect('order_issue')
                if article and not _re.match(r'\s*\d{2,3}', article):
                    messages.error(request, "Mehnat kodeksi moddasini raqam bilan yozing (masalan: «161-modda 2-qism 5-band») yoki bo'sh qoldiring.")
                    return redirect('order_issue')
                shared_extra['dismissal_reason'] = name
                shared_extra['labor_code_article'] = article
                if request.POST.get('other_reason_save') and not DismissalReason.objects.filter(name=name).exists():
                    DismissalReason.objects.create(name=name, labor_code_article=article)
            elif reason_id:
                reason = DismissalReason.objects.filter(pk=reason_id).first()
                if reason:
                    shared_extra['dismissal_reason'] = reason.name
                    shared_extra['labor_code_article'] = reason.labor_code_article

        elif order_type == Order.OrderType.LEAVE:
            start_date_str = request.POST.get('leave_start')
            end_date_str = request.POST.get('leave_end')
            try:
                start_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else order_date
                end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None
            except ValueError:
                messages.error(request, "Ta'til sanalari noto'g'ri kiritildi.")
                return redirect('order_issue')
            leave_type = 'UNPAID' if force_unpaid else request.POST.get('leave_type', 'PAID')
            shared_extra['leave_type'] = leave_type
            shared_extra['leave_type_display'] = (
                "Ish haqi saqlangan holda" if leave_type == 'PAID' else "Ish haqi saqlanmagan holda"
            )

        elif order_type == Order.OrderType.TRANSFER:
            new_unit_id = request.POST.get('new_staff_unit')
            transfer_date_str = request.POST.get('transfer_date')
            if not new_unit_id:
                messages.error(request, "Yangi shtat birligini (lavozimni) tanlang.")
                return redirect('order_issue')
            try:
                start_date = datetime.datetime.strptime(transfer_date_str, '%Y-%m-%d').date() if transfer_date_str else order_date
            except ValueError:
                messages.error(request, "O'tkazish sanasi noto'g'ri kiritildi.")
                return redirect('order_issue')
            new_unit = get_object_or_404(StaffUnit.objects.select_related('department', 'position'), pk=new_unit_id)
            shared_extra['new_staff_unit_id'] = new_unit_id
            shared_extra['new_position'] = new_unit.position.title
            shared_extra['new_department'] = new_unit.department.name

        elif order_type == Order.OrderType.SALARY_CHANGE:
            new_salary_str = request.POST.get('new_salary')
            salary_date_str = request.POST.get('salary_change_date')
            try:
                start_date = datetime.datetime.strptime(salary_date_str, '%Y-%m-%d').date() if salary_date_str else order_date
                new_salary = Decimal(new_salary_str)
            except (ValueError, InvalidOperation, TypeError):
                messages.error(request, "Yangi maosh miqdori yoki sana noto'g'ri kiritildi.")
                return redirect('order_issue')
            shared_extra['new_salary'] = str(new_salary)

        try:
            with transaction.atomic():
                order_number = Order.generate_next_number(order_type, order_date.year)     # barcha xodimlar uchun BITTA raqam
                created = []
                for employee in employees:
                    extra_data = dict(shared_extra)
                    curr = employee.current_employment
                    if order_type == Order.OrderType.DISMISSAL:
                        if curr:
                            extra_data['old_position'] = curr.position.title
                            extra_data['old_department'] = curr.department.name
                        comp = manual_comp
                        if not comp:        # yozilmagan bo'lsa — avtomatik: ishlangan oylar x 1,75 kun (har bir xodim uchun alohida)
                            from apps.orders.services import leave_compensation_text
                            comp = leave_compensation_text(employee, curr.start_date if curr else employee.hire_date, end_date)
                        if comp:
                            extra_data['compensation_text'] = comp
                    elif order_type == Order.OrderType.TRANSFER:
                        needed = curr.rate if curr else 1
                        if not (curr and curr.staff_unit_id == new_unit.pk):
                            added = new_unit.ensure_capacity(needed)     # bo'sh o'rin yetmasa shtat avtomatik oshiriladi
                            if added:
                                messages.info(request, f"«{new_unit.position.title}» shtat soni {added} ga oshirildi.")
                        if curr:
                            extra_data['old_position'] = curr.position.title
                            extra_data['old_department'] = curr.department.name
                    elif order_type == Order.OrderType.SALARY_CHANGE and curr:
                        extra_data['old_salary'] = str(curr.salary)

                    created.append(Order.objects.create(
                        order_type=order_type, order_number=order_number, order_date=order_date,
                        start_date=start_date, end_date=end_date, employee=employee, basis=basis,
                        status=Order.Status.APPROVED, created_by=request.user, approved_by=request.user,
                        extra_data=extra_data,
                    ))

                # Word fayl: bitta xodim — shablon bo'yicha; bir nechta — bitta umumiy hujjat (1, 2, 3-band)
                if len(created) == 1:
                    generate_order_docx(created[0])
                else:
                    generate_group_order_docx(created)
                for order in created:
                    apply_order_effects(order)

            who = f"{len(created)} nafar xodim uchun " if len(created) > 1 else ""
            messages.success(request, f"{who}Buyruq № {created[0].order_number} muvaffaqiyatli chiqarildi!")
            return redirect('order_detail', pk=created[0].pk)

        except Exception as e:
            logger.exception("Buyruq chiqarishda xatolik (turi=%s)", order_type)
            messages.error(request, f"Buyruq chiqarishda xatolik yuz berdi: {str(e)}")
            return redirect('order_issue')

    employees = Employee.objects.filter(status__in=['ACTIVE', 'ON_LEAVE']).order_by('last_name', 'first_name')
    staff_units = StaffUnit.objects.filter(is_active=True, is_deleted=False).select_related('department', 'position')
    dismissal_reasons = DismissalReason.objects.filter(is_active=True)

    return render(request, 'orders/issue_order.html', {
        'employees': employees,
        'staff_units': staff_units,
        'dismissal_reasons': dismissal_reasons,
        'today': datetime.date.today().strftime('%Y-%m-%d'),
        'preselected_ids': [i for i in request.GET.getlist('employee') if i],
    })


@login_required
def contract_list_view(request):
    """Mehnat shartnomalari reyestri: har oylik alohida guruhlash, filtr va qidiruv."""
    qs = Contract.objects.select_related('employee', 'employment__position', 'employment__department').order_by('-contract_date', '-id')

    selected_year = request.GET.get('year', '')
    selected_month = request.GET.get('month', '')
    if selected_year and selected_year.isdigit():
        qs = qs.filter(contract_date__year=int(selected_year))
    if selected_month and selected_month.isdigit():
        qs = qs.filter(contract_date__month=int(selected_month))

    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(contract_number__icontains=q) |
            Q(employee__last_name__icontains=q) |
            Q(employee__first_name__icontains=q) |
            Q(employee__tabel_number__icontains=q)
        )

    contract_type = request.GET.get('type', '')
    if contract_type:
        qs = qs.filter(contract_type=contract_type)

    # Mavjud oylar
    all_dates = Contract.objects.dates('contract_date', 'month', order='DESC')
    months_list = []
    for dt in all_dates:
        m_name = UZBEK_MONTHS.get(dt.month, '').capitalize()
        months_list.append({
            'year': dt.year,
            'month': dt.month,
            'label': f"{dt.year}-yil {m_name}",
            'count': Contract.objects.filter(contract_date__year=dt.year, contract_date__month=dt.month).count()
        })

    # Oylar bo'yicha guruhlash
    monthly_groups = []
    grouped_dates = qs.dates('contract_date', 'month', order='DESC')
    for d in grouped_dates:
        m_contracts = list(qs.filter(contract_date__year=d.year, contract_date__month=d.month))
        m_name = UZBEK_MONTHS.get(d.month, '').capitalize()
        monthly_groups.append({
            'year': d.year,
            'month': d.month,
            'title': f"{d.year}-yil {m_name} oyi shartnomalari",
            'contracts': m_contracts,
            'count': len(m_contracts),
        })

    view_mode = request.GET.get('view', 'folders')

    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'orders/contract_list.html', {
        'page_obj': page_obj,
        'monthly_groups': monthly_groups,
        'months_list': months_list,
        'search_query': q,
        'selected_type': contract_type,
        'selected_year': selected_year,
        'selected_month': selected_month,
        'view_mode': view_mode,
        'total_count': qs.count(),
    })

@login_required
def contract_detail_view(request, pk):
    """Mehnat shartnomasi tafsilotlari."""
    contract = get_object_or_404(Contract.objects.select_related('employee', 'employment__position', 'employment__department'), pk=pk)
    return render(request, 'orders/contract_detail.html', {'contract': contract})

@login_required
@hr_or_admin_required
def contract_generate_docx_view(request, pk):
    """Mehnat shartnomasi uchun Word faylini generatsiya qilish."""
    contract = get_object_or_404(Contract, pk=pk)
    try:
        generate_contract_docx(contract)
        messages.success(request, f"Mehnat shartnomasi № {contract.contract_number} uchun Word fayli shakllantirildi!")
    except Exception as e:
        logger.exception("Shartnoma #%s uchun Word faylini yaratishda xatolik", contract.pk)
        messages.error(request, f"Word faylini yaratishda xatolik: {str(e)}")
    return redirect('contract_detail', pk=contract.pk)

@login_required
def job_description_list_view(request):
    """Lavozim yo'riqnomalari reyestri: bo'limlar bo'yicha papkalar va filtr."""
    from apps.structure.models import Position, Department
    qs = JobDescription.objects.select_related('position', 'employee', 'employment__department', 'position__department').order_by('-id')

    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(position__title__icontains=q) |
            Q(employee__last_name__icontains=q) |
            Q(employee__first_name__icontains=q)
        )

    dept_id = request.GET.get('dept', '')
    if dept_id and dept_id.isdigit():
        qs = qs.filter(Q(position__department_id=int(dept_id)) | Q(employment__department_id=int(dept_id)))

    pos_id = request.GET.get('pos', '')
    if pos_id and pos_id.isdigit():
        qs = qs.filter(position_id=int(pos_id))

    departments = Department.objects.filter(is_deleted=False)
    positions = Position.objects.filter(is_deleted=False)

    # Bo'limlar bo'yicha guruhlash
    dept_groups = []
    for d in departments:
        items = list(qs.filter(Q(position__department=d) | Q(employment__department=d)))
        if items:
            dept_groups.append({
                'department': d,
                'title': f"{d.name} bo'limi yo'riqnomalari",
                'items': items,
                'count': len(items)
            })

    view_mode = request.GET.get('view', 'folders')

    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'orders/job_description_list.html', {
        'page_obj': page_obj,
        'dept_groups': dept_groups,
        'departments': departments,
        'positions': positions,
        'search_query': q,
        'selected_dept': dept_id,
        'selected_pos': pos_id,
        'view_mode': view_mode,
        'total_count': qs.count(),
    })

@login_required
def job_description_detail_view(request, pk):
    """Lavozim yo'riqnomasi tafsiloti."""
    jd = get_object_or_404(JobDescription.objects.select_related('position', 'employee', 'employment__department'), pk=pk)
    return render(request, 'orders/job_description_detail.html', {'jd': jd})

@login_required
@hr_or_admin_required
def job_description_generate_docx_view(request, pk):
    """Lavozim yo'riqnomasi uchun Word faylini shakllantirish."""
    jd = get_object_or_404(JobDescription, pk=pk)
    try:
        generate_job_description_docx(jd)
        messages.success(request, f"«{jd.position.title}» lavozim yo'riqnomasi Word fayli shakllantirildi!")
    except Exception as e:
        logger.exception("Lavozim yo'riqnomasi #%s uchun Word faylini yaratishda xatolik", jd.pk)
        messages.error(request, f"Word yaratishda xatolik: {str(e)}")
    return redirect('job_description_detail', pk=jd.pk)



