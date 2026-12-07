"""Shtat jadvalini Excel formatiga eksport qilish moduli."""

import io
from decimal import Decimal
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from .models import Department

def export_staff_schedule_to_excel():
    """Shtat jadvalini Excel (.xlsx) faylga aylantiradi."""
    departments = Department.objects.filter(
        is_active=True, is_deleted=False
    ).prefetch_related('staff_units__position').order_by('order', 'name')

    wb = Workbook()
    ws = wb.active
    ws.title = "Shtat Jadvali"

    # Sarlavha
    ws.merge_cells('A1:H1')
    t_cell = ws['A1']
    t_cell.value = "SHTAT JADVALI VA ISH HAQI FONDI"
    t_cell.font = Font(name='Calibri', size=15, bold=True, color='1E293B')
    t_cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 32

    ws.merge_cells('A2:H2')
    sub_cell = ws['A2']
    sub_cell.value = f"Sana: {timezone.now().strftime('%d.%m.%Y')} holatiga"
    sub_cell.font = Font(name='Calibri', size=10, italic=True, color='64748B')
    sub_cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 20

    # Jadval ikki qavatli sarlavhasi
    ws.merge_cells('A4:A5')
    ws['A4'] = "№"
    ws.merge_cells('B4:B5')
    ws['B4'] = "Bo'lim / Lavozim"
    ws.merge_cells('C4:E4')
    ws['C4'] = "Shtat birligi"
    ws['C5'] = "Jami"
    ws['D5'] = "Band"
    ws['E5'] = "Bo'sh"
    ws.merge_cells('F4:F5')
    ws['F4'] = "Oklad (so'm)"
    ws.merge_cells('G4:G5')
    ws['G4'] = "Ustama (so'm)"
    ws.merge_cells('H4:H5')
    ws['H4'] = "Oylik Fond (so'm)"

    header_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='1E293B', end_color='1E293B', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    for row_idx in [4, 5]:
        ws.row_dimensions[row_idx].height = 20
        for col_idx in range(1, 9):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = thin_border

    current_row = 6
    grand_qty = Decimal('0.0')
    grand_filled = Decimal('0.0')
    grand_vacant = Decimal('0.0')
    grand_fund = Decimal('0.0')

    dept_fill = PatternFill(start_color='F1F5F9', end_color='F1F5F9', fill_type='solid')
    dept_font = Font(name='Calibri', size=11, bold=True, color='0F172A')

    summary_fill = PatternFill(start_color='E2E8F0', end_color='E2E8F0', fill_type='solid')
    summary_font = Font(name='Calibri', size=10, bold=True, color='1E293B')

    for dept in departments:
        units = dept.staff_units.filter(is_active=True, is_deleted=False)
        
        # Bo'lim satri
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=8)
        d_cell = ws.cell(row=current_row, column=1, value=f"  {dept.name}")
        d_cell.font = dept_font
        d_cell.fill = dept_fill
        d_cell.alignment = Alignment(horizontal='left', vertical='center')
        for c in range(1, 9):
            ws.cell(row=current_row, column=c).border = thin_border
        ws.row_dimensions[current_row].height = 24
        current_row += 1

        d_qty = Decimal('0.0')
        d_filled = Decimal('0.0')
        d_fund = Decimal('0.0')

        for u_idx, unit in enumerate(units, 1):
            vacant = max(Decimal('0.0'), unit.quantity - unit.filled_quantity)
            fund = unit.total_monthly_fund

            d_qty += unit.quantity
            d_filled += unit.filled_quantity
            d_fund += fund

            ws.row_dimensions[current_row].height = 20
            r_data = [
                u_idx,
                f"    {unit.position.title}",
                float(unit.quantity),
                float(unit.filled_quantity),
                float(vacant),
                float(unit.salary),
                float(unit.bonus),
                float(fund)
            ]

            for c_idx, val in enumerate(r_data, 1):
                c = ws.cell(row=current_row, column=c_idx, value=val)
                c.font = Font(name='Calibri', size=10)
                c.border = thin_border
                if c_idx == 1:
                    c.alignment = Alignment(horizontal='center', vertical='center')
                elif c_idx == 2:
                    c.alignment = Alignment(horizontal='left', vertical='center')
                elif c_idx in [3, 4, 5]:
                    c.alignment = Alignment(horizontal='center', vertical='center')
                else:
                    c.alignment = Alignment(horizontal='right', vertical='center')
                    c.number_format = '#,##0'

            current_row += 1

        # Bo'lim jami satri
        ws.row_dimensions[current_row].height = 22
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=2)
        c_sub = ws.cell(row=current_row, column=1, value=f"{dept.short_name or dept.name} jami:")
        c_sub.font = summary_font
        c_sub.alignment = Alignment(horizontal='right', vertical='center')

        d_vacant = max(Decimal('0.0'), d_qty - d_filled)
        sum_data = {
            3: float(d_qty),
            4: float(d_filled),
            5: float(d_vacant),
            6: "—",
            7: "—",
            8: float(d_fund)
        }

        for c_idx in range(1, 9):
            cell = ws.cell(row=current_row, column=c_idx)
            cell.fill = summary_fill
            cell.border = thin_border
            if c_idx in sum_data:
                cell.value = sum_data[c_idx]
                cell.font = summary_font
                if c_idx in [3, 4, 5]:
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                elif c_idx == 8:
                    cell.alignment = Alignment(horizontal='right', vertical='center')
                    cell.number_format = '#,##0'
                else:
                    cell.alignment = Alignment(horizontal='center', vertical='center')

        grand_qty += d_qty
        grand_filled += d_filled
        grand_vacant += d_vacant
        grand_fund += d_fund
        current_row += 1

    # Korxona bo'yicha umumiy jami
    ws.row_dimensions[current_row].height = 26
    ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=2)
    grand_label = ws.cell(row=current_row, column=1, value="JAMI KORXONA BO'YICHA:")
    grand_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    grand_fill = PatternFill(start_color='0F172A', end_color='0F172A', fill_type='solid')

    grand_data = {
        3: float(grand_qty),
        4: float(grand_filled),
        5: float(grand_vacant),
        6: "—",
        7: "—",
        8: float(grand_fund)
    }

    for c_idx in range(1, 9):
        cell = ws.cell(row=current_row, column=c_idx)
        cell.fill = grand_fill
        cell.border = thin_border
        cell.font = grand_font
        if c_idx in grand_data:
            cell.value = grand_data[c_idx]
            if c_idx in [3, 4, 5]:
                cell.alignment = Alignment(horizontal='center', vertical='center')
            elif c_idx == 8:
                cell.alignment = Alignment(horizontal='right', vertical='center')
                cell.number_format = '#,##0'
            else:
                cell.alignment = Alignment(horizontal='center', vertical='center')
        elif c_idx == 1:
            cell.alignment = Alignment(horizontal='right', vertical='center')

    # Ustun kengliklari
    col_widths = {1: 6, 2: 35, 3: 12, 4: 12, 5: 12, 6: 18, 7: 18, 8: 22}
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Shtat_Jadvali_{timezone.now().strftime('%Y%m%d')}.xlsx"
    from apps.core.translit import localize_xlsx
    response = HttpResponse(
        localize_xlsx(output.getvalue()),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
