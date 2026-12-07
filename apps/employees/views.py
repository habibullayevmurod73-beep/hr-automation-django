"""Xodimlar ro'yxati va xodim kartochkasi ko'rinishlari."""

import logging
from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from .models import Employee, Employment
from .exports import export_employees_to_excel
from .imports import import_employees_from_excel, generate_import_template
from apps.accounts.decorators import hr_or_admin_required

logger = logging.getLogger(__name__)

@login_required
def employee_list_view(request):
    """Xodimlar ro'yxati: qidiruv, filtr, saralash."""
    from apps.orders.services import sync_leave_statuses
    sync_leave_statuses()
    qs = Employee.objects.select_related().order_by('last_name', 'first_name')

    # Qidiruv
    q = request.GET.get('q', '')
    if q:
        # Qidiruv ikkala yozuvda ham ishlaydi: kirillda yozilgan so'rov lotin yozuvdagi ismlarni ham topadi (va aksincha)
        from apps.core.translit import convert_text, LATIN, CYRILLIC
        variants = {q, convert_text(q, LATIN), convert_text(q, CYRILLIC)}
        cond = Q()
        for v in variants:
            cond |= (Q(first_name__icontains=v) | Q(last_name__icontains=v) | Q(middle_name__icontains=v) |
                     Q(tabel_number__icontains=v) | Q(phone__icontains=v))
        qs = qs.filter(cond)

    # Bo'lim filtri
    dept_id = request.GET.get('dept', '')
    if dept_id:
        qs = qs.filter(employments__department_id=dept_id, employments__status='ACTIVE').distinct()

    # Holat filtri
    status = request.GET.get('status', 'WORKING')
    if status == 'ALL':
        qs = Employee.all_objects.order_by('last_name', 'first_name')
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(tabel_number__icontains=q)
            )
    elif status == 'WORKING':
        qs = qs.filter(status__in=[Employee.Status.ACTIVE, Employee.Status.ON_LEAVE])
    elif status:
        qs = qs.filter(status=status)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    from apps.structure.models import Department
    departments = Department.objects.filter(is_active=True, is_deleted=False)

    return render(request, 'employees/employee_list.html', {
        'page_obj': page_obj,
        'search_query': q,
        'selected_status': status,
        'selected_dept': dept_id,
        'departments': departments,
        'total_count': paginator.count,
        'status_choices': Employee.Status.choices,
    })

@login_required
def employee_detail_view(request, pk):
    """Xodim kartochkasi - barcha ma'lumot, ish tarixi, hujjatlar."""
    from apps.orders.services import sync_leave_statuses
    sync_leave_statuses()
    employee = get_object_or_404(Employee.all_objects, pk=pk)
    employments = employee.employments.select_related('position', 'department', 'staff_unit').order_by('-start_date')
    orders = employee.orders.order_by('-order_date')
    contracts = employee.contracts.order_by('-contract_date')
    job_descs = employee.job_descriptions.order_by('-id')

    return render(request, 'employees/employee_detail.html', {
        'employee': employee,
        'employments': employments,
        'current_employment': employee.current_employment,
        'orders': orders,
        'contracts': contracts,
        'job_descs': job_descs,
        'show_sensitive': request.user.can_view_sensitive_data,
    })

@login_required
def employee_export_excel_view(request):
    """Filtr bo'yicha xodimlarni Excelga eksport qilish."""
    qs = Employee.objects.select_related().order_by('last_name', 'first_name')

    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(first_name__icontains=q) |
            Q(last_name__icontains=q) |
            Q(middle_name__icontains=q) |
            Q(tabel_number__icontains=q) |
            Q(phone__icontains=q)
        )

    dept_id = request.GET.get('dept', '')
    if dept_id:
        qs = qs.filter(employments__department_id=dept_id, employments__status='ACTIVE').distinct()

    status = request.GET.get('status', 'WORKING')
    if status == 'ALL':
        qs = Employee.all_objects.order_by('last_name', 'first_name')
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(tabel_number__icontains=q)
            )
    elif status == 'WORKING':
        qs = qs.filter(status__in=[Employee.Status.ACTIVE, Employee.Status.ON_LEAVE])
    elif status:
        qs = qs.filter(status=status)

    return export_employees_to_excel(qs)

@login_required
@hr_or_admin_required
def employee_import_view(request):
    """Xodimlarni Excel fayldan ommaviy yuklash ko'rinishi."""
    success_count = None
    errors = []

    if request.method == 'POST' and request.FILES.get('excel_file'):
        excel_file = request.FILES['excel_file']
        if not excel_file.name.endswith(('.xlsx', '.xls')):
            messages.error(request, "Faqat Excel fayllari (.xlsx, .xls) qabul qilinadi.")
        else:
            try:
                success_count, errors = import_employees_from_excel(excel_file)
                if success_count > 0:
                    messages.success(request, f"{success_count} nafar xodim muvaffaqiyatli bazaga qo'shildi!")
                if errors:
                    messages.warning(request, f"{len(errors)} ta satrda xatolik aniqlandi.")
            except Exception as e:
                logger.exception("Excel fayldan xodimlarni import qilishda xatolik")
                messages.error(request, f"Faylni o'qishda xatolik yuz berdi: {str(e)}")

    return render(request, 'employees/employee_import.html', {
        'success_count': success_count,
        'errors': errors,
    })

@login_required
def employee_import_template_view(request):
    """Namunaviy Excel shablonini yuklab berish."""
    content = generate_import_template()
    response = HttpResponse(
        content,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="xodimlar_namunaviy_shablon.xlsx"'
    return response

def _resolve_staff_unit(raw):
    """Formadan kelgan qiymatni shtat birligiga aylantiradi: raqam — mavjud shtat birligi, "p<id>" — shtat birligi
    hali ochilmagan lavozim (u holda 0 shtatli birlik avtomatik ochiladi)."""
    from decimal import Decimal
    from apps.structure.models import Position, StaffUnit
    raw = str(raw or '')
    if raw.startswith('p'):
        pos = Position.objects.select_related('department').get(pk=int(raw[1:]))
        unit = StaffUnit.objects.filter(position=pos, is_deleted=False).first()
        return unit or StaffUnit.objects.create(
            department=pos.department, position=pos, quantity=Decimal('0'), salary=pos.base_salary)
    return StaffUnit.objects.select_related('department', 'position').get(pk=int(raw))


def _wizard_unit_options():
    """Qabul oynalari uchun ro'yxat: barcha shtat birliklari + shtat birligi hali yo'q lavozimlar."""
    from apps.structure.models import Position, StaffUnit
    units = list(StaffUnit.objects.filter(is_active=True, is_deleted=False).select_related('department', 'position')
                 .order_by('department__name', 'position__title'))
    with_units = {u.position_id for u in units}
    extra = [p for p in Position.objects.filter(is_deleted=False, is_active=True).select_related('department')
             .order_by('department__name', 'title') if p.pk not in with_units]
    return units, extra


def _create_single_hire(*, last_name, first_name, middle_name, gender, birth_date, passport, pinfl,
                         phone, email, address, education, specialty,
                         staff_unit, hire_date, salary, rate, contract_type, probation_months,
                         order_basis, order_number, request_user):
    """Bitta xodim uchun Employee, Employment, Order (HIRE), Contract va JobDescription
    yozuvlarini yaratadi va Contract/JobDescription hujjatlarini generatsiya qiladi.

    `order_number` berilmasa (None), o'zi avtomatik navbatdagi raqamni oladi — guruh holda
    ishga qabul qilishda bir nechta xodim BITTA umumiy raqamni bo'lishishi uchun tashqaridan
    tayyor raqam beriladi. Buyruqning o'z .docx fayli chaqiruvchi tomonidan alohida
    generatsiya qilinadi (yakka holda `generate_order_docx`, guruh holda `generate_group_order_docx`).
    """
    from apps.core.utils import assign_registry_number
    from apps.core.models import CompanySettings
    from apps.orders.models import Order, Contract, JobDescription
    from apps.orders.services import generate_contract_docx, generate_job_description_docx

    # Istalgan lavozimga qabul qilish mumkin: bo'sh o'rin yetmasa shtat soni avtomatik oshiriladi
    extended = staff_unit.ensure_capacity(rate)

    # Avval ishlagan (bo'shatilgan) xodim qayta qabul qilinsa — yangi xodim yaratilmaydi, mavjud yozuv qayta ochiladi
    previous = Employee.objects.filter(pinfl=pinfl).first()
    if previous and previous.status != Employee.Status.DISMISSED:
        raise ValueError(f"JShShIR ({pinfl}) bo'yicha ishlayotgan xodim allaqachon mavjud: {previous.full_name}.")
    if previous:
        employee = previous
        employee.status = Employee.Status.ACTIVE
        employee.dismissal_date = None
        employee.hire_date = hire_date
        for field, value in (('passport_series_number', passport), ('phone', phone), ('email', email),
                             ('address_residential', address), ('education', education), ('specialty', specialty)):
            if value:
                setattr(employee, field, value)
        if birth_date and not employee.birth_date:
            employee.birth_date = birth_date
        employee.save()
    else:
        employee = Employee.objects.create(
            first_name=first_name,
            last_name=last_name,
            middle_name=middle_name,
            gender=gender,
            birth_date=birth_date,
            passport_series_number=passport,
            pinfl=pinfl,
            phone=phone,
            email=email,
            address_residential=address,
            education=education,
            specialty=specialty,
            hire_date=hire_date,
            status=Employee.Status.ACTIVE
        )
    assign_registry_number(employee)   # qayta qabulda ham yangi ketma-ket Ro'yxat nomeri beriladi (qog'oz amaliyoti)
    employee.save(update_fields=['registry_number'])

    employment = Employment.objects.create(
        employee=employee,
        department=staff_unit.department,
        position=staff_unit.position,
        staff_unit=staff_unit,
        start_date=hire_date,
        salary=salary if salary > 0 else staff_unit.effective_salary,
        rate=rate,
        status=Employment.Status.ACTIVE
    )

    if not order_number:
        order_number = Order.generate_next_number('HIRE', hire_date.year)

    order_content = (
        f"{employee.full_name} {hire_date.strftime('%d.%m.%Y')} yildan boshlab "
        f"{staff_unit.department.name} ga {staff_unit.position.title} lavozimiga ishga qabul qilinsin."
    )
    order = Order.objects.create(
        order_type=Order.OrderType.HIRE,
        order_number=order_number,
        order_date=hire_date,
        employee=employee,
        basis=order_basis,
        status=Order.Status.APPROVED,
        created_by=request_user,
        approved_by=request_user,
        extra_data={
            'content': order_content,
            'salary': str(employment.salary),
        }
    )

    cs = CompanySettings.get_settings()
    contract_num = Contract.generate_next_number(hire_date.year)
    contract = Contract.objects.create(
        contract_number=contract_num,
        contract_date=hire_date,
        employee=employee,
        employment=employment,
        contract_type=contract_type,
        salary=employment.salary,
        probation_months=probation_months,
        working_hours=cs.default_working_hours,
        vacation_days=cs.default_vacation_days
    )
    generate_contract_docx(contract)

    job_desc = JobDescription.objects.create(
        position=staff_unit.position,
        employee=employee,
        employment=employment,
        is_acknowledged=True,
        acknowledged_at=hire_date
    )
    generate_job_description_docx(job_desc)

    order.unit_extended = extended
    return employee, order


@login_required
@hr_or_admin_required
def employee_hire_wizard_view(request):
    """
    Ishga qabul qilish avtomatlashtirilgan oynasi (Wizard).
    Bir vaqtning o'zida:
    1. Xodimni bazaga kiritadi
    2. Shtat birligini band qiladi
    3. Ishga qabul qilish buyrug'ini chiqaradi va Word (.docx) yaratadi
    4. Mehnat shartnomasini tuzadi va Word (.docx) yaratadi
    5. Lavozim yo'riqnomasini biriktiradi va Word (.docx) yaratadi
    """
    from decimal import Decimal
    import datetime
    from django.db import transaction
    from apps.structure.models import StaffUnit
    from apps.orders.services import generate_order_docx

    if request.method == 'POST':
        # 1. Xodim ma'lumotlari
        last_name = request.POST.get('last_name', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        middle_name = request.POST.get('middle_name', '').strip()
        gender = request.POST.get('gender', 'MALE')
        birth_date_str = request.POST.get('birth_date')
        passport = request.POST.get('passport', '').strip().upper()
        pinfl = request.POST.get('pinfl', '').strip()
        phone = request.POST.get('phone', '').strip()
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        education = request.POST.get('education', 'BACHELOR')
        specialty = request.POST.get('specialty', '').strip()

        # 2. Ishga qabul shartlari
        staff_unit_id = request.POST.get('staff_unit')
        hire_date_str = request.POST.get('hire_date')
        salary_str = request.POST.get('salary', '0')
        rate_str = request.POST.get('rate', '1.0')
        contract_type = request.POST.get('contract_type', 'INDEFINITE')
        probation_months = int(request.POST.get('probation_months') or 0)
        order_basis = request.POST.get('order_basis', 'Xodimning arizasi va mehnat shartnomasi').strip()

        # Validatsiya
        if not (last_name and first_name and passport and pinfl and staff_unit_id and hire_date_str):
            messages.error(request, "Iltimos, barcha majburiy maydonlarni to'ldiring.")
            return redirect('employee_hire_wizard')

        if len(pinfl) != 14 or not pinfl.isdigit():
            messages.error(request, "JShShIR (PINFL) 14 ta raqamdan iborat bo'lishi shart.")
            return redirect('employee_hire_wizard')

        if Employee.objects.filter(pinfl=pinfl).exclude(status=Employee.Status.DISMISSED).exists():
            messages.error(request, f"PINFL ({pinfl}) bo'yicha ishlayotgan xodim allaqachon mavjud.")
            return redirect('employee_hire_wizard')

        try:
            birth_date = datetime.datetime.strptime(birth_date_str, '%Y-%m-%d').date() if birth_date_str else None
            hire_date = datetime.datetime.strptime(hire_date_str, '%Y-%m-%d').date()
            salary = Decimal(salary_str or '0')     # bo'sh bo'lsa lavozim okladi olinadi
            rate = Decimal(rate_str)
            staff_unit = _resolve_staff_unit(staff_unit_id)

            with transaction.atomic():
                employee, order = _create_single_hire(
                    last_name=last_name, first_name=first_name, middle_name=middle_name,
                    gender=gender, birth_date=birth_date, passport=passport, pinfl=pinfl,
                    phone=phone, email=email, address=address, education=education, specialty=specialty,
                    staff_unit=staff_unit, hire_date=hire_date, salary=salary, rate=rate,
                    contract_type=contract_type, probation_months=probation_months,
                    order_basis=order_basis, order_number=None, request_user=request.user,
                )
                generate_order_docx(order)
                if order.unit_extended:
                    messages.info(request, f"«{staff_unit.position.title}» shtat soni {order.unit_extended} ga oshirildi (bo‘sh o‘rin yetmagani uchun).")

            # Muvaffaqiyatli yakunlandi
            return redirect('employee_hire_success', employee_id=employee.pk)

        except Exception as e:
            logger.exception("Ishga qabul qilish wizard'ida xatolik (PINFL=%s)", pinfl)
            messages.error(request, f"Ishga qabul qilishda xatolik yuz berdi: {str(e)}")
            return redirect('employee_hire_wizard')

    # GET request
    staff_units = StaffUnit.objects.filter(is_active=True, is_deleted=False).select_related('department', 'position')
    
    # Faqat bo'sh o'rni bor shtat birliklari
    available_units, extra_positions = _wizard_unit_options()

    from apps.core.models import CompanySettings
    return render(request, 'employees/hire_wizard.html', {
        'extra_positions': extra_positions,
        'available_units': available_units,
        'all_units': staff_units,
        'today': datetime.date.today().strftime('%Y-%m-%d'),
        'education_choices': Employee.Education.choices,
        'default_probation_months': CompanySettings.get_settings().default_probation_months,
    })


@login_required
@hr_or_admin_required
def employee_group_hire_wizard_view(request):
    """
    Guruh holda ishga qabul qilish: bir kunda bir nechta xodimni BITTA buyruq
    raqami ostida (1, 2, 3-band qilib) birlashtirib ishga qabul qiladi.
    Har bir xodim uchun alohida Employee/Employment/Contract/JobDescription
    yaratiladi, lekin barchasi uchun BITTA birlashtirilgan Buyruq (.docx) chiqadi.
    """
    import re
    import datetime
    from decimal import Decimal
    from django.db import transaction
    from apps.structure.models import StaffUnit
    from apps.orders.models import Order
    from apps.orders.services import generate_group_order_docx

    if request.method == 'POST':
        hire_date_str = request.POST.get('hire_date')
        contract_type = request.POST.get('contract_type', 'INDEFINITE')
        order_basis = request.POST.get('order_basis', "Xodimlarning arizalari va mehnat shartnomalari").strip()

        indices = sorted(set(
            int(match.group(1))
            for key in request.POST
            for match in [re.match(r'^last_name_(\d+)$', key)]
            if match
        ))

        if not hire_date_str:
            messages.error(request, "Ishga qabul sanasini kiriting.")
            return redirect('employee_group_hire_wizard')

        if len(indices) < 2:
            messages.error(request, "Guruh holda ishga qabul qilish uchun kamida 2 nafar xodim kiriting.")
            return redirect('employee_group_hire_wizard')

        try:
            hire_date = datetime.datetime.strptime(hire_date_str, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, "Ishga qabul sanasi formati noto'g'ri.")
            return redirect('employee_group_hire_wizard')

        rows = []
        for i in indices:
            last_name = request.POST.get(f'last_name_{i}', '').strip()
            first_name = request.POST.get(f'first_name_{i}', '').strip()
            middle_name = request.POST.get(f'middle_name_{i}', '').strip()
            gender = request.POST.get(f'gender_{i}', 'MALE')
            birth_date_str = request.POST.get(f'birth_date_{i}')
            passport = request.POST.get(f'passport_{i}', '').strip().upper()
            pinfl = request.POST.get(f'pinfl_{i}', '').strip()
            phone = request.POST.get(f'phone_{i}', '').strip()
            email = request.POST.get(f'email_{i}', '').strip()
            address = request.POST.get(f'address_{i}', '').strip()
            education = request.POST.get(f'education_{i}', 'BACHELOR')
            specialty = request.POST.get(f'specialty_{i}', '').strip()
            staff_unit_id = request.POST.get(f'staff_unit_{i}')
            salary_str = request.POST.get(f'salary_{i}', '0')
            rate_str = request.POST.get(f'rate_{i}', '1.0')
            probation_months = int(request.POST.get(f'probation_months_{i}') or 0)

            if not (last_name and first_name and passport and pinfl and staff_unit_id):
                messages.error(request, f"{i}-xodim uchun barcha majburiy maydonlarni to'ldiring.")
                return redirect('employee_group_hire_wizard')

            if len(pinfl) != 14 or not pinfl.isdigit():
                messages.error(request, f"{i}-xodim uchun JShShIR (PINFL) 14 ta raqamdan iborat bo'lishi shart.")
                return redirect('employee_group_hire_wizard')

            if Employee.objects.filter(pinfl=pinfl).exclude(status=Employee.Status.DISMISSED).exists():
                messages.error(request, f"PINFL ({pinfl}) bo'yicha ishlayotgan xodim allaqachon mavjud ({i}-xodim).")
                return redirect('employee_group_hire_wizard')

            try:
                birth_date = datetime.datetime.strptime(birth_date_str, '%Y-%m-%d').date() if birth_date_str else None
                staff_unit = _resolve_staff_unit(staff_unit_id)
            except (ValueError, StaffUnit.DoesNotExist):
                messages.error(request, f"{i}-xodim uchun ma'lumotlar noto'g'ri kiritilgan.")
                return redirect('employee_group_hire_wizard')

            rows.append(dict(
                last_name=last_name, first_name=first_name, middle_name=middle_name,
                gender=gender, birth_date=birth_date, passport=passport, pinfl=pinfl,
                phone=phone, email=email, address=address, education=education, specialty=specialty,
                staff_unit=staff_unit, salary=Decimal(salary_str or '0'), rate=Decimal(rate_str or '1.0'),
                probation_months=probation_months,
            ))

        try:
            with transaction.atomic():
                order_number = Order.generate_next_number('HIRE', hire_date.year)
                created_orders = []
                for row in rows:
                    employee, order = _create_single_hire(
                        **row, hire_date=hire_date, contract_type=contract_type,
                        order_basis=order_basis, order_number=order_number, request_user=request.user,
                    )
                    created_orders.append(order)

                generate_group_order_docx(created_orders)

            messages.success(
                request,
                f"{len(created_orders)} nafar xodim Buyruq № {order_number} ostida muvaffaqiyatli ishga qabul qilindi!"
            )
            return redirect('order_detail', pk=created_orders[0].pk)

        except Exception as e:
            logger.exception("Guruh holda ishga qabul qilishda xatolik")
            messages.error(request, f"Ishga qabul qilishda xatolik yuz berdi: {str(e)}")
            return redirect('employee_group_hire_wizard')

    staff_units = StaffUnit.objects.filter(is_active=True, is_deleted=False).select_related('department', 'position')
    available_units, extra_positions = _wizard_unit_options()

    from apps.core.models import CompanySettings
    return render(request, 'employees/group_hire_wizard.html', {
        'extra_positions': extra_positions,
        'available_units': available_units,
        'today': datetime.date.today().strftime('%Y-%m-%d'),
        'education_choices': Employee.Education.choices,
        'default_probation_months': CompanySettings.get_settings().default_probation_months,
    })


@login_required
def employee_hire_success_view(request, employee_id):
    """Ishga qabul qilish muvaffaqiyatli yakunlanganda barcha Word fayllarini ko'rsatish sahifasi."""
    employee = get_object_or_404(Employee, pk=employee_id)
    employment = employee.current_employment
    hire_order = employee.orders.filter(order_type='HIRE').first()
    contract = getattr(employment, 'contract', None) if employment else None
    job_desc = employee.job_descriptions.first()

    return render(request, 'employees/hire_success.html', {
        'employee': employee,
        'employment': employment,
        'hire_order': hire_order,
        'contract': contract,
        'job_desc': job_desc,
    })






# =============================================================================
#  BO'SHATISH ASOSLARI (DismissalReason) — Qo'shish / Tahrirlash / O'chirish
# =============================================================================

@login_required
@hr_or_admin_required
def dismissal_reason_list_view(request):
    """Bo'shatish asoslari ro'yxati va yangi asos qo'shish."""
    from .models import DismissalReason

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        article = request.POST.get('labor_code_article', '').strip()
        if not name or not article:
            messages.error(request, "Asos nomi va Mehnat kodeksi moddasini kiriting.")
        else:
            DismissalReason.objects.create(
                name=name, labor_code_article=article,
                description=request.POST.get('description', '').strip(),
            )
            messages.success(request, f"«{name}» bo'shatish asosi qo'shildi!")
        return redirect('dismissal_reason_list')

    return render(request, 'employees/dismissal_reasons.html', {
        'reasons': DismissalReason.objects.filter(is_deleted=False).order_by('name'),
    })


@login_required
@hr_or_admin_required
def dismissal_reason_update_view(request, pk):
    from .models import DismissalReason
    reason = get_object_or_404(DismissalReason, pk=pk)
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        article = request.POST.get('labor_code_article', '').strip()
        if not name or not article:
            messages.error(request, "Asos nomi va Mehnat kodeksi moddasini kiriting.")
        else:
            reason.name = name
            reason.labor_code_article = article
            reason.description = request.POST.get('description', '').strip()
            reason.is_active = request.POST.get('is_active') == 'on'
            reason.save()
            messages.success(request, "Bo'shatish asosi yangilandi!")
    return redirect('dismissal_reason_list')


@login_required
@hr_or_admin_required
def dismissal_reason_delete_view(request, pk):
    from .models import DismissalReason
    if request.method == 'POST':
        reason = get_object_or_404(DismissalReason, pk=pk)
        reason.delete()
        messages.success(request, f"«{reason.name}» arxivlandi.")
    return redirect('dismissal_reason_list')
