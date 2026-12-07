"""Tizim boshqaruv paneli (dashboard) va Audit jurnali ko'rinishlari."""

import logging
from decimal import Decimal
import datetime
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages as django_messages
from django.core.paginator import Paginator
from django.utils import timezone
from apps.accounts.decorators import admin_required
from apps.core.models import AuditLog, DocumentTemplate, CompanySettings
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import Employee, Employment
from apps.orders.models import Order

logger = logging.getLogger(__name__)


def _is_valid_docx(uploaded_file):
    """Fayl haqiqatan ham ochiladigan Word (.docx) hujjati ekanligini tekshiradi."""
    import docx as docx_lib
    try:
        docx_lib.Document(uploaded_file)
        return True
    except Exception:
        return False
    finally:
        uploaded_file.seek(0)


@login_required
def dashboard_view(request):
    """Asosiy boshqaruv paneli (Dashboard)."""
    from apps.orders.services import sync_leave_statuses
    sync_leave_statuses()
    today = timezone.now().date()
    current_month = today.month
    current_year = today.year

    # 1. Xodimlar soni va holatlari
    total_employees = Employee.objects.count()
    active_employees = Employee.objects.filter(status=Employee.Status.ACTIVE).count()
    on_leave_employees = Employee.objects.filter(status=Employee.Status.ON_LEAVE).count()
    dismissed_employees = Employee.objects.filter(status=Employee.Status.DISMISSED).count()

    # 2. Shtat birliklari va vakansiyalar
    staff_units = StaffUnit.objects.filter(is_active=True, is_deleted=False)
    total_staff = sum((su.quantity for su in staff_units), Decimal('0.0'))
    total_filled = sum((su.filled_quantity for su in staff_units), Decimal('0.0'))
    total_vacant = max(Decimal('0.0'), total_staff - total_filled)
    fill_percentage = int((total_filled / total_staff * 100)) if total_staff > 0 else 0

    # 3. Shu oydagi o'zgarishlar (qabul va bo'shatishlar)
    hired_this_month = Employee.objects.filter(
        hire_date__year=current_year,
        hire_date__month=current_month
    ).count()

    dismissed_this_month = Employee.all_objects.filter(
        status=Employee.Status.DISMISSED,
        dismissal_date__year=current_year,
        dismissal_date__month=current_month
    ).count()

    # 4. Muddati tugayotgan shartnomalar (keyingi 30 kun ichida)
    next_30_days = today + datetime.timedelta(days=30)
    expiring_contracts = Employment.objects.filter(
        status='ACTIVE',
        end_date__isnull=False,
        end_date__gte=today,
        end_date__lte=next_30_days
    ).select_related('employee', 'position', 'department')[:5]

    # 5. Shu oyda tug'ilgan kunlar
    birthdays_this_month = Employee.objects.filter(
        status=Employee.Status.ACTIVE,
        birth_date__month=current_month
    ).order_by('birth_date__day')[:5]

    # 6. Oxirgi buyruqlar
    recent_orders = Order.objects.select_related('employee').order_by('-order_date', '-id')[:6]

    # 7. Oxirgi audit loglar (Admin va HR uchun)
    recent_audit_logs = AuditLog.objects.select_related('user').order_by('-created_at')[:6]

    context = {
        'total_employees': total_employees,
        'active_employees': active_employees,
        'on_leave_employees': on_leave_employees,
        'dismissed_employees': dismissed_employees,
        'total_staff': total_staff,
        'total_filled': total_filled,
        'total_vacant': total_vacant,
        'fill_percentage': fill_percentage,
        'hired_this_month': hired_this_month,
        'dismissed_this_month': dismissed_this_month,
        'expiring_contracts': expiring_contracts,
        'birthdays_this_month': birthdays_this_month,
        'recent_orders': recent_orders,
        'recent_audit_logs': recent_audit_logs,
        'today': today,
    }
    return render(request, 'core/dashboard.html', context)

@admin_required
def audit_log_view(request):
    """Audit jurnali sahifasi (faqat Administrator uchun)."""
    queryset = AuditLog.objects.select_related('user').all()

    # Filtrlash
    action = request.GET.get('action')
    if action:
        queryset = queryset.filter(action=action)

    model_name = request.GET.get('model_name')
    if model_name:
        queryset = queryset.filter(model_name=model_name)

    search = request.GET.get('q')
    if search:
        queryset = queryset.filter(
            object_repr__icontains=search
        ) | queryset.filter(
            object_id__icontains=search
        ) | queryset.filter(
            user__username__icontains=search
        )

    paginator = Paginator(queryset, 25)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Filtrlash uchun unikal modellar ro'yxati
    models_list = AuditLog.objects.values_list('model_name', flat=True).distinct()

    context = {
        'page_obj': page_obj,
        'selected_action': action or '',
        'selected_model': model_name or '',
        'search_query': search or '',
        'models_list': models_list,
        'action_choices': AuditLog.ACTION_CHOICES,
    }
    return render(request, 'core/audit_log.html', context)

@login_required
def template_list_view(request):
    """Hujjat shablonlari ro'yxati va yangi shablon yuklash."""
    from django.contrib import messages
    from apps.structure.models import Position
    
    if request.method == 'POST' and request.user.can_edit:
        name = request.POST.get('name')
        template_type = request.POST.get('template_type')
        position_id = request.POST.get('position') or None
        description = request.POST.get('description', '')
        file = request.FILES.get('file')

        if not name or not template_type or not file:
            messages.error(request, "Iltimos, barcha majburiy maydonlarni to'ldiring.")
        elif not file.name.endswith('.docx'):
            messages.error(request, "Faqat Word (.docx) formatidagi shablonlar qabul qilinadi.")
        elif not _is_valid_docx(file):
            messages.error(request, "Fayl haqiqiy Word (.docx) formatida emas yoki buzilgan.")
        else:
            try:
                # Lavozimga xos bo'lishi mumkin bo'lgan turlar: lavozim yo'riqnomasi va mehnat shartnomasi
                if template_type in ('JOB_DESCRIPTION', 'CONTRACT') and position_id:
                    DocumentTemplate.objects.filter(template_type=template_type, position_id=position_id).update(is_active=False)
                    pos = Position.objects.get(pk=position_id)
                else:
                    DocumentTemplate.objects.filter(template_type=template_type, position__isnull=True).update(is_active=False)
                    pos = None

                tmpl = DocumentTemplate.objects.create(
                    name=name,
                    template_type=template_type,
                    position=pos,
                    file=file,
                    description=description,
                    is_active=True
                )
                messages.success(request, f"«{name}» shabloni muvaffaqiyatli yuklandi va faollashtirildi!")
            except Exception as e:
                logger.exception("Hujjat shablonini saqlashda xatolik")
                messages.error(request, f"Shablonni saqlashda xatolik: {str(e)}")

        return redirect('template_list')

    templates = DocumentTemplate.objects.filter(is_deleted=False).select_related('position').order_by('template_type', '-version')
    positions = Position.objects.filter(is_deleted=False).select_related('department')

    # Toifalar bo'yicha ajratish
    order_types = [
        'HIRE_ORDER', 'DISMISSAL_ORDER', 'TRANSFER_ORDER', 
        'LEAVE_ORDER', 'TRIP_ORDER', 'BONUS_ORDER', 
        'DISCIPLINARY_ORDER', 'SALARY_ORDER'
    ]

    return render(request, 'core/template_list.html', {
        'templates': templates,
        'order_templates': [t for t in templates if t.template_type in order_types],
        'job_desc_templates': [t for t in templates if t.template_type == 'JOB_DESCRIPTION'],
        'schedule_templates': [t for t in templates if t.template_type == 'STAFF_SCHEDULE'],
        'other_templates': [t for t in templates if t.template_type == 'OTHER'],
        'contract_templates': [t for t in templates if t.template_type == 'CONTRACT'],
        'positions': positions,
        'template_types': DocumentTemplate.TEMPLATE_TYPES,
    })


@login_required
def download_sample_template(request, template_type):
    """Namunaviy .docx shablon faylini generatsiya qilib yuklab beradi."""
    from django.http import HttpResponse
    from apps.orders.services import generate_sample_template_docx

    file_bytes, filename = generate_sample_template_docx(template_type)
    if not file_bytes:
        from django.contrib import messages
        messages.error(request, "Bu turdagi namunaviy shablon topilmadi.")
        return redirect('template_list')

    response = HttpResponse(
        file_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@admin_required
def settings_view(request):
    """Tashkilot sozlamalari sahifasi — faqat Administrator uchun."""
    settings_obj = CompanySettings.get_settings()

    if request.method == 'POST':
        # Barcha maydonlarni saqlash
        settings_obj.org_name = request.POST.get('org_name', settings_obj.org_name).strip()
        settings_obj.org_leader_title = request.POST.get('org_leader_title', settings_obj.org_leader_title).strip()
        settings_obj.leader_full_name = request.POST.get('leader_full_name', settings_obj.leader_full_name).strip()
        settings_obj.leader_short_name = request.POST.get('leader_short_name', settings_obj.leader_short_name).strip()
        settings_obj.address = request.POST.get('address', settings_obj.address).strip()
        settings_obj.city = request.POST.get('city', settings_obj.city).strip()
        settings_obj.phone = request.POST.get('phone', '').strip()
        settings_obj.inn = request.POST.get('inn', '').strip()
        settings_obj.default_working_hours = request.POST.get('default_working_hours', settings_obj.default_working_hours).strip()
        settings_obj.deputy_leader_title = request.POST.get('deputy_leader_title', '').strip()
        settings_obj.deputy_leader_full_name = request.POST.get('deputy_leader_full_name', '').strip()
        settings_obj.deputy_leader_short_name = request.POST.get('deputy_leader_short_name', '').strip()

        vacation_days = request.POST.get('default_vacation_days', '21')
        try:
            settings_obj.default_vacation_days = int(vacation_days)
        except (ValueError, TypeError):
            settings_obj.default_vacation_days = 21

        probation_months = request.POST.get('default_probation_months', '3')
        try:
            settings_obj.default_probation_months = max(0, int(probation_months))
        except (ValueError, TypeError):
            settings_obj.default_probation_months = 3

        next_registry_number = request.POST.get('next_registry_number', '1')
        try:
            settings_obj.next_registry_number = max(1, int(next_registry_number))
        except (ValueError, TypeError):
            pass

        for field in ('order_start_number', 'contract_start_number'):
            try:
                new_value = max(1, int(request.POST.get(field, '1')))
            except (ValueError, TypeError):
                continue
            if new_value != getattr(settings_obj, field):
                settings_obj.numbering_year = timezone.now().year
            setattr(settings_obj, field, new_value)

        if request.FILES.get('logo'):
            settings_obj.logo = request.FILES['logo']
        if request.POST.get('remove_logo') == 'on':
            settings_obj.logo = None

        script = request.POST.get('document_script')
        if script in ('LATIN', 'CYRILLIC'):
            settings_obj.document_script = script

        settings_obj.save()
        from apps.core.translit import reset_script_cache
        reset_script_cache()
        django_messages.success(request, "Tashkilot sozlamalari muvaffaqiyatli saqlandi!")
        return redirect('settings')

    from apps.employees.models import DismissalReason
    from apps.accounts.models import User
    management_cards = {
        'departments': Department.objects.filter(is_deleted=False).count(),
        'positions': Position.objects.filter(is_deleted=False).count(),
        'staff_units': StaffUnit.objects.filter(is_deleted=False).count(),
        'dismissal_reasons': DismissalReason.objects.filter(is_deleted=False).count(),
        'templates': DocumentTemplate.objects.filter(is_deleted=False).count(),
        'users': User.objects.count(),
    }

    from apps.core import backup as backup_module
    try:
        backups = backup_module.list_backups()[:15]
    except Exception:
        backups = []
    return render(request, 'core/settings.html', {
        'backups': backups, 'keep_auto': backup_module.KEEP_AUTO,
        'settings': settings_obj,
        'counts': management_cards,
    })
