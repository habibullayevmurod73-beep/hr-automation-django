"""Tashkiliy tuzilma: Bo'limlar, Lavozimlar va Shtat jadvali ko'rinishlari."""

from decimal import Decimal, InvalidOperation
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.utils import timezone
from .models import Department, Position, StaffUnit
from .exports import export_staff_schedule_to_excel
from apps.accounts.decorators import hr_or_admin_required

@login_required
def staff_schedule_view(request):
    """Shtat jadvali — bo'limlar va shtat birliklari."""
    departments = Department.objects.filter(
        is_active=True, is_deleted=False
    ).prefetch_related('staff_units__position').order_by('order', 'name')

    dept_data = []
    grand_total_qty = Decimal('0.0')
    grand_total_filled = Decimal('0.0')
    grand_total_fund = Decimal('0.0')

    for dept in departments:
        units = dept.staff_units.filter(is_active=True, is_deleted=False)
        dept_qty = sum((u.quantity for u in units), Decimal('0.0'))
        dept_filled = sum((u.filled_quantity for u in units), Decimal('0.0'))
        dept_fund = sum((u.total_monthly_fund for u in units), Decimal('0.0'))

        dept_data.append({
            'dept': dept,
            'units': units,
            'qty': dept_qty,
            'filled': dept_filled,
            'vacant': max(Decimal('0.0'), dept_qty - dept_filled),
            'fund': dept_fund,
        })
        grand_total_qty += dept_qty
        grand_total_filled += dept_filled
        grand_total_fund += dept_fund

    from .roster import build_staff_roster
    context = {
        'roster': build_staff_roster(),
        'dept_data': dept_data,
        'grand_total_qty': grand_total_qty,
        'grand_total_filled': grand_total_filled,
        'grand_total_vacant': max(Decimal('0.0'), grand_total_qty - grand_total_filled),
        'grand_total_fund': grand_total_fund,
        'today': timezone.now().date(),
    }
    return render(request, 'structure/staff_schedule.html', context)


@login_required
def department_list_view(request):
    """Bo'limlar va lavozimlar boshqaruvi sahifasi."""
    departments = Department.objects.filter(
        is_deleted=False
    ).order_by('order', 'name')

    dept_data = []
    for dept in departments:
        positions = dept.positions.filter(is_deleted=False)
        dept_data.append({
            'dept': dept,
            'positions': positions,
            'staff_count': dept.total_staff_count,
            'filled_count': dept.total_filled_count,
            'vacant_count': dept.total_vacant_count,
        })

    # Qaysi lavozim yo'riqnomasi boshqa (o'xshash) lavozimdan olinayotgani: {lavozim_pk: o'xshash_lavozim_pk}
    position_extra = {p.pk: {'order': p.document_order}
                      for p in Position.objects.filter(is_deleted=False)}
    similar_map = {
        pos.pk: pos.job_description_template.position_id
        for pos in Position.objects.filter(is_deleted=False, job_description_template__isnull=False).select_related('job_description_template')
        if pos.job_description_template.position_id and pos.job_description_template.position_id != pos.pk
    }
    return render(request, 'structure/department_list.html', {
        'position_extra': position_extra,
        'dept_doc_names': {d.pk: d.document_name for d in departments},
        'similar_map': similar_map,
        'dept_data': dept_data,
        'all_departments': departments,
        'all_positions': Position.objects.filter(is_deleted=False).select_related('department').order_by('department__name', 'title'),
    })

@login_required
def staff_schedule_export_excel_view(request):
    """Shtat jadvalini («Список работников» shaklida) Excelga eksport qilish."""
    from .roster import export_staff_roster_to_excel
    return export_staff_roster_to_excel()


@login_required
def staff_schedule_export_word_view(request):
    """Shtat jadvalini («Список работников» shaklida) Wordga eksport qilish."""
    from .roster import export_staff_roster_to_word
    return export_staff_roster_to_word()


@login_required
def staff_units_export_excel_view(request):
    """Shtat birliklari (jami/band/bo'sh/fond) jadvalini Excelga eksport qilish."""
    return export_staff_schedule_to_excel()


# =============================================================================
#  BO'LIM (Department) — Qo'shish / Tahrirlash / O'chirish
# =============================================================================

@login_required
@hr_or_admin_required
def department_create_view(request):
    """Yangi bo'lim qo'shish."""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        short_name = request.POST.get('short_name', '').strip()
        parent_id = request.POST.get('parent') or None

        if not name:
            messages.error(request, "Bo'lim nomini kiriting.")
        else:
            Department.objects.create(name=name, short_name=short_name, parent_id=parent_id,
                                      document_name=request.POST.get('document_name', '').strip())
            messages.success(request, f"«{name}» bo'limi muvaffaqiyatli qo'shildi!")
    return redirect('department_list')


@login_required
@hr_or_admin_required
def department_update_view(request, pk):
    """Bo'lim ma'lumotlarini tahrirlash."""
    dept = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        if not name:
            messages.error(request, "Bo'lim nomini kiriting.")
        else:
            dept.name = name
            dept.short_name = request.POST.get('short_name', '').strip()
            dept.parent_id = request.POST.get('parent') or None
            dept.document_name = request.POST.get('document_name', '').strip()
            dept.is_active = request.POST.get('is_active') == 'on'
            dept.save()
            messages.success(request, f"«{dept.name}» bo'limi yangilandi!")
    return redirect('department_list')


@login_required
@hr_or_admin_required
def department_delete_view(request, pk):
    """Bo'limni arxivlash (soft delete)."""
    if request.method == 'POST':
        dept = get_object_or_404(Department, pk=pk)
        if dept.positions.filter(is_deleted=False).exists():
            messages.error(request, f"«{dept.name}» bo'limida hali lavozimlar mavjud — avval ularni o'chiring.")
        else:
            dept.delete()
            messages.success(request, f"«{dept.name}» bo'limi arxivlandi.")
    return redirect('department_list')


# =============================================================================
#  LAVOZIM (Position) — Qo'shish / Tahrirlash / O'chirish
# =============================================================================

def _int_or(value, default):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _similar_template_for(position_id):
    """Tanlangan "o'xshash lavozim"ning faol yo'riqnoma shabloni (yo'q bo'lsa None)."""
    if not position_id:
        return None
    from apps.core.models import DocumentTemplate
    return DocumentTemplate.objects.filter(
        template_type='JOB_DESCRIPTION', position_id=position_id, is_active=True, is_deleted=False
    ).first()


@login_required
@hr_or_admin_required
def position_create_view(request):
    """Yangi lavozim qo'shish."""
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        department_id = request.POST.get('department')
        category = request.POST.get('category', '').strip()
        base_salary_str = request.POST.get('base_salary', '0')

        if not title or not department_id:
            messages.error(request, "Lavozim nomi va bo'limni kiriting.")
        else:
            try:
                base_salary = Decimal(base_salary_str or '0')
            except InvalidOperation:
                base_salary = Decimal('0')
            position = Position.objects.create(
                title=title, department_id=department_id, category=category, base_salary=base_salary,
                job_description_template=_similar_template_for(request.POST.get('similar_position')),
                document_order=_int_or(request.POST.get('document_order'), 100),
            )
            try:
                quantity = Decimal(request.POST.get('staff_quantity') or '0')
            except InvalidOperation:
                quantity = Decimal('0')
            if quantity > 0:
                StaffUnit.objects.create(
                    department_id=department_id, position=position,
                    quantity=quantity, salary=base_salary,
                )
                messages.success(
                    request,
                    f"«{title}» lavozimi va {quantity} ta shtat birligi qo'shildi — endi xodim qabul qilishda tanlash mumkin."
                )
            else:
                messages.warning(
                    request,
                    f"«{title}» lavozimi qo'shildi (shtat soni 0). Xodim qabul qilishda shu lavozimni tanlasangiz, "
                    f"shtat birligi avtomatik ochiladi."
                )
    return redirect('department_list')


@login_required
@hr_or_admin_required
def position_update_view(request, pk):
    """Lavozim ma'lumotlarini tahrirlash."""
    pos = get_object_or_404(Position, pk=pk)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        department_id = request.POST.get('department')
        if not title or not department_id:
            messages.error(request, "Lavozim nomi va bo'limni kiriting.")
        else:
            try:
                pos.base_salary = Decimal(request.POST.get('base_salary') or '0')
            except InvalidOperation:
                pass
            pos.title = title
            pos.department_id = department_id
            pos.category = request.POST.get('category', '').strip()
            pos.document_order = _int_or(request.POST.get('document_order'), pos.document_order)
            pos.is_active = request.POST.get('is_active') == 'on'
            similar = _similar_template_for(request.POST.get('similar_position'))
            if similar:
                pos.job_description_template = similar
            elif pos.job_description_template_id and pos.job_description_template.position_id != pos.pk:
                pos.job_description_template = None      # o'xshash lavozim tanlovi olib tashlandi
            pos.save()
            messages.success(request, f"«{pos.title}» lavozimi yangilandi!")
    return redirect('department_list')


@login_required
@hr_or_admin_required
def position_delete_view(request, pk):
    """Lavozimni arxivlash (soft delete)."""
    if request.method == 'POST':
        pos = get_object_or_404(Position, pk=pk)
        if pos.staff_units.filter(is_deleted=False).exists():
            messages.error(request, f"«{pos.title}» lavozimida hali shtat birliklari mavjud — avval ularni o'chiring.")
        else:
            pos.delete()
            messages.success(request, f"«{pos.title}» lavozimi arxivlandi.")
    return redirect('department_list')


# =============================================================================
#  SHTAT BIRLIGI (StaffUnit) — Qo'shish / Tahrirlash / O'chirish
# =============================================================================

@login_required
@hr_or_admin_required
def staff_unit_create_view(request):
    """Yangi shtat birligi qo'shish."""
    if request.method == 'POST':
        department_id = request.POST.get('department')
        position_id = request.POST.get('position')
        quantity_str = request.POST.get('quantity', '1.0')
        salary_str = request.POST.get('salary', '0')
        bonus_str = request.POST.get('bonus', '0')

        if not department_id or not position_id:
            messages.error(request, "Bo'lim va lavozimni tanlang.")
        else:
            try:
                quantity = Decimal(quantity_str or '1.0')
                salary = Decimal(salary_str or '0')
                bonus = Decimal(bonus_str or '0')
            except InvalidOperation:
                messages.error(request, "Shtat soni, oklad yoki ustama noto'g'ri kiritildi.")
                return redirect('department_list')

            StaffUnit.objects.create(
                department_id=department_id, position_id=position_id,
                quantity=quantity, salary=salary, bonus=bonus
            )
            messages.success(request, "Yangi shtat birligi muvaffaqiyatli qo'shildi!")
    return redirect('department_list')


@login_required
@hr_or_admin_required
def staff_unit_update_view(request, pk):
    """Shtat birligini tahrirlash."""
    unit = get_object_or_404(StaffUnit, pk=pk)
    if request.method == 'POST':
        try:
            unit.quantity = Decimal(request.POST.get('quantity') or unit.quantity)
            unit.salary = Decimal(request.POST.get('salary') or unit.salary)
            unit.bonus = Decimal(request.POST.get('bonus') or '0')
        except InvalidOperation:
            messages.error(request, "Shtat soni, oklad yoki ustama noto'g'ri kiritildi.")
            return redirect('department_list')

        unit.is_active = request.POST.get('is_active') == 'on'
        unit.save()
        messages.success(request, "Shtat birligi yangilandi!")
    return redirect('department_list')


@login_required
@hr_or_admin_required
def staff_unit_delete_view(request, pk):
    """Shtat birligini arxivlash (soft delete) — band qilingan bo'lsa rad etiladi."""
    if request.method == 'POST':
        unit = get_object_or_404(StaffUnit, pk=pk)
        if unit.filled_quantity > Decimal('0.0'):
            messages.error(request, "Bu shtat birligida faol xodim(lar) bor — avval ularni bo'shating.")
        else:
            unit.delete()
            messages.success(request, "Shtat birligi arxivlandi.")
    return redirect('department_list')


WIPE_CONFIRM_TEXT = 'HAMMASINI OCHIRISH'


def _backup_before_wipe():
    """O'chirishdan oldin bazani (SQLite) va yaratilgan hujjatlarni zaxiralaydi.
    Zaxira papkasi yo'lini qaytaradi; SQLite bo'lmasa xatolik ko'taradi."""
    import shutil
    from pathlib import Path
    from django.conf import settings

    db = settings.DATABASES['default']
    if 'sqlite' not in db['ENGINE']:
        raise RuntimeError("Avtomatik zaxira faqat SQLite uchun ishlaydi.")
    stamp = timezone.now().strftime('%Y%m%d_%H%M%S')
    backup_dir = Path(settings.BASE_DIR) / 'backups' / f'oldingi_holat_{stamp}'
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(db['NAME'], backup_dir / 'db.sqlite3')
    for folder in ('generated', 'photos'):
        src = Path(settings.MEDIA_ROOT) / folder
        if src.exists():
            shutil.copytree(src, backup_dir / folder)
    return backup_dir


@login_required
def structure_reset_view(request):
    """Barcha kadrlar ma'lumotlarini butunlay o'chirish (faqat Administrator):
    xodimlar, ish joylari, buyruqlar, shartnomalar, yo'riqnomalar, bo'limlar,
    lavozimlar, shtat birliklari va yaratilgan hujjat fayllari.
    Foydalanuvchilar, tashkilot sozlamalari, hujjat shablonlari va bo'shatish
    asoslari saqlanadi. O'chirishdan oldin avtomatik zaxira nusxa olinadi;
    zaxira olinmasa hech narsa o'chirilmaydi."""
    import shutil
    from pathlib import Path
    from django.conf import settings
    from django.db import transaction
    from apps.core.models import AuditLog
    from apps.employees.models import Employee, Employment
    from apps.orders.models import Order, Contract, JobDescription

    if not request.user.is_admin_role:
        messages.error(request, "Bu amal faqat Administrator uchun.")
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('settings')

    if request.POST.get('confirm_text', '').strip() != WIPE_CONFIRM_TEXT:
        messages.error(request, "Tasdiqlash so'zi noto'g'ri. Hech narsa o'chirilmadi.")
        return redirect('settings')

    try:
        backup_dir = _backup_before_wipe()
    except Exception:
        messages.error(request, "Zaxira nusxa olib bo'lmadi, shuning uchun hech narsa o'chirilmadi.")
        return redirect('settings')

    with transaction.atomic():
        Order.all_objects.all().delete()
        JobDescription.all_objects.all().delete()
        Contract.all_objects.all().delete()
        Employment.all_objects.all().delete()
        Employee.all_objects.all().delete()
        StaffUnit.all_objects.all().delete()
        Position.all_objects.all().delete()
        Department.all_objects.all().delete()
        AuditLog.objects.filter(model_name__in=[
            'Employee', 'Employment', 'Department', 'Position', 'StaffUnit',
            'Order', 'Contract', 'JobDescription',
        ]).delete()

    for folder in ('generated', 'photos'):
        shutil.rmtree(Path(settings.MEDIA_ROOT) / folder, ignore_errors=True)

    messages.success(
        request,
        f"Barcha kadrlar ma'lumotlari butunlay o'chirildi. Zaxira nusxa: {backup_dir}"
    )
    return redirect('department_list')
