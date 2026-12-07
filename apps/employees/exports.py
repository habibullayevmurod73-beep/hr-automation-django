"""Xodimlarni Excel formatiga eksport qilish moduli."""

import io
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from .models import Employee


def _leave_history_lines(emp):
    """Xodimning barcha tasdiqlangan ta'tillari sana tartibida — har biri alohida qatorda:
    "1) Buyruq №19 (05.09.2026): har yilgi, 12.05.2025–12.05.2026 ish yili uchun, 05.09.2026–25.09.2026 (21 kun)"."""
    from apps.orders.models import Order
    from apps.orders.services import leave_work_year_dates

    orders = Order.objects.filter(employee=emp, order_type='LEAVE', status='APPROVED').order_by('start_date', 'order_date', 'id')
    lines = []
    for n, o in enumerate(orders, start=1):
        start, end = o.start_date or o.order_date, o.end_date
        extra = o.extra_data or {}
        unpaid = extra.get('leave_type') == 'UNPAID'
        kind = "ish haqi saqlanmagan" if unpaid else "har yilgi"
        year = ""
        dates = None if unpaid else leave_work_year_dates(emp, start)
        if dates:
            year = f", {dates[0]:%d.%m.%Y}–{dates[1]:%d.%m.%Y} ish yili uchun"
        period = f"{start:%d.%m.%Y}–{end:%d.%m.%Y}" if end else f"{start:%d.%m.%Y} dan"
        days = f" ({(end - start).days + 1} kun)" if end else ""
        number = f"№{o.order_number}" if o.order_number and o.order_number != "—" else "№—"
        lines.append(f"{n}) Buyruq {number} ({o.order_date:%d.%m.%Y}): {kind}{year}, {period}{days}")
    return lines


def export_employees_to_excel(queryset=None):
    """Xodimlar ro'yxati va shaxsiy ma'lumotlari jamlanmasini Excel (.xlsx) faylga aylantiradi."""
    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()

    if queryset is None:
        queryset = Employee.objects.select_related().order_by('last_name', 'first_name')

    wb = Workbook()
    ws = wb.active
    ws.title = "Xodimlar"

    headers = [
        "№", "F.I.Sh.", "Yoshi", "Jinsi", "Tug'ilgan sana",
        "JShShIR", "STIR", "Pasport raqami", "Berilgan sana", "Amal qilish muddati",
        "Kim tomonidan berilgan", "Lavozimi", "Ish boshlangan sana",
        "Mehnat shartnomasi", "Joriy holati", "Mehnat ta'tillari (ketma-ket)",
    ]
    last_col_letter = get_column_letter(len(headers))

    # Sarlavha (tashkilot nomi va STIR)
    ws.merge_cells(f'A1:{last_col_letter}1')
    title_cell = ws['A1']
    title_text = cs.org_name.upper()
    if cs.inn:
        title_text += f" — STIR: {cs.inn}"
    title_cell.value = title_text
    title_cell.font = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    title_cell.fill = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')
    title_cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 32

    ws.merge_cells(f'A2:{last_col_letter}2')
    sub_cell = ws['A2']
    sub_cell.value = "Xodimlar ro'yxati va shaxsiy ma'lumotlari"
    sub_cell.font = Font(name='Calibri', size=11, italic=True, color='1E3A8A')
    sub_cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 22

    header_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='2563EB', end_color='2563EB', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    ws.row_dimensions[4].height = 30
    for col_idx, header_text in enumerate(headers, 1):
        cell = ws.cell(row=4, column=col_idx, value=header_text)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

    data_font = Font(name='Calibri', size=10)
    center_align = Alignment(horizontal='center', vertical='center')
    left_align = Alignment(horizontal='left', vertical='center')

    for idx, emp in enumerate(queryset, start=1):
        row_num = idx + 4
        leave_lines = _leave_history_lines(emp)
        ws.row_dimensions[row_num].height = max(20, 14 * max(1, len(leave_lines)) + 6)

        curr = emp.current_employment
        pos_title = curr.position.title if curr else "—"
        contract = emp.contracts.order_by('-contract_date', '-id').first()
        contract_display = f"№ {contract.contract_number}, {contract.contract_date.strftime('%d.%m.%Y')}" if contract else "—"

        row_data = [
            idx,
            emp.full_name,
            emp.age if emp.age is not None else "—",
            emp.get_gender_display(),
            emp.birth_date.strftime('%d.%m.%Y') if emp.birth_date else "—",
            emp.pinfl or "—",
            emp.inn or "—",
            emp.passport_series_number or "—",
            emp.passport_issue_date.strftime('%d.%m.%Y') if emp.passport_issue_date else "—",
            emp.passport_expiry_date.strftime('%d.%m.%Y') if emp.passport_expiry_date else "—",
            emp.passport_issued_by or "—",
            pos_title,
            emp.hire_date.strftime('%d.%m.%Y') if emp.hire_date else "—",
            contract_display,
            emp.status_detail_display,
            "\n".join(leave_lines) if leave_lines else "—",
        ]

        for col_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=row_num, column=col_idx, value=val)
            cell.font = data_font
            cell.border = thin_border
            if col_idx in [1, 3, 4, 5, 9, 10, 13]:
                cell.alignment = center_align
            elif col_idx == len(headers):
                cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)
            else:
                cell.alignment = left_align

    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.row in [1, 2]:
                continue
            if cell.value:
                max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)
    ws.column_dimensions[last_col_letter].width = 78      # ta'tillar ro'yxati (qatorlarga bo'lingan)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Xodimlar_Jamlanma_{timezone.now().strftime('%Y%m%d_%H%M')}.xlsx"
    from apps.core.translit import localize_xlsx
    response = HttpResponse(
        localize_xlsx(output.getvalue()),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
