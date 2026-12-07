"""Shtat jadvali — «Список работников» shaklida: bo'limlar bo'yicha guruhlangan xodimlar ro'yxati
(№, Ф.И.О., Наименование должностей, Месячный оклад, Приняты дата) va har bir bo'lim hamda umumiy «Итого»
(stavka/xodimlar soni). Web sahifa, Word va Excel uchun bitta ma'lumot manbai."""

import io
import re
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone

UZ_MONTHS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun',
             'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']

COLUMNS = ['№', 'F.I.Sh.', 'Lavozim nomi', 'Oylik maosh', 'Qabul sanasi']
TOTAL_LABEL = 'Jami'


def _fmt_num(value) -> str:
    """Stavka yoki son: 1.5 -> "1,5", 32.0 -> "32"."""
    d = Decimal(str(value)).normalize()
    txt = format(d, 'f')
    return txt.replace('.', ',')


def fmt_salary(value) -> str:
    """4600000 -> "4 600 000" (bo'sh/0 bo'lsa — bo'sh qator)."""
    if not value or Decimal(value) <= 0:
        return ''
    return f"{int(value):,}".replace(',', ' ')


def roster_title(cs, today=None) -> str:
    today = today or timezone.now().date()
    m = re.search(r'["“«]\s*(.+?)\s*["”»]', cs.org_name or '')
    name = m.group(1) if m else (cs.org_name or '')
    return f'"{name}" MChJ xodimlari ro‘yxati — {today.year}-yil {UZ_MONTHS[today.month - 1]} holatiga'


def build_staff_roster(today=None):
    """Joriy ishlayotgan xodimlar (faol va ta'tildagi) bo'limlar bo'yicha. Qaytaradi:
    {'title', 'groups': [{'name', 'rows': [...], 'count', 'stavka', 'total'}], 'count', 'stavka', 'total'}."""
    from apps.core.models import CompanySettings
    from apps.employees.models import Employment
    from apps.structure.models import Department

    cs = CompanySettings.get_settings()
    employments = list(
        Employment.objects.filter(status='ACTIVE', employee__status__in=['ACTIVE', 'ON_LEAVE'])
        .select_related('employee', 'position', 'department', 'staff_unit__position')
    )
    by_dept = {}
    for e in employments:
        by_dept.setdefault(e.department_id, []).append(e)

    groups, grand_count, grand_stavka = [], 0, Decimal('0')
    departments = Department.objects.filter(pk__in=by_dept.keys()).order_by('order', 'name')
    for dept in departments:
        items = sorted(by_dept[dept.pk], key=lambda e: (
            e.position.document_order, e.position.title, e.employee.registry_number or 10 ** 6, e.employee.full_name))
        rows, stavka = [], Decimal('0')
        for n, e in enumerate(items, start=1):
            title = e.position.title
            if e.rate < 1:
                title += f" ({_fmt_num(e.rate)} stavka, o‘rindoshlik)"
            salary = e.effective_salary
            rows.append({
                'no': n,
                'fio': e.employee.full_name.upper(),
                'position': title,
                'salary': salary,
                'salary_text': fmt_salary(salary),
                'hire_date': e.start_date.strftime('%d.%m.%Y') if e.start_date else '',
            })
            stavka += e.rate
        groups.append({
            'name': dept.document_name or dept.name,
            'rows': rows, 'count': len(rows), 'stavka': stavka,
            'total': f"{_fmt_num(stavka)}/{len(rows)}",
        })
        grand_count += len(rows)
        grand_stavka += stavka
    return {
        'title': roster_title(cs, today), 'groups': groups, 'count': grand_count, 'stavka': grand_stavka,
        'total': f"{_fmt_num(grand_stavka)}/{grand_count}",
    }


# ---------------------------------------------------------------- Word
def export_staff_roster_to_word():
    import docx
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    data = build_staff_roster()
    doc = docx.Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Cm(29.7), Cm(21.0)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(1.5), Cm(1.0), Cm(1.0), Cm(1.0)

    def style_run(run, size=10, bold=False):
        run.font.size = Pt(size)
        run.bold = bold
        rpr = run._r.get_or_add_rPr()
        fonts = rpr.find(qn('w:rFonts'))
        if fonts is None:
            fonts = OxmlElement('w:rFonts')
            rpr.insert(0, fonts)
        for attr in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'):
            fonts.set(qn(attr), 'Times New Roman')

    for text in ('Xodimlar ro‘yxati', data['title']):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        style_run(p.add_run(text), 10, True)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

    widths = [Cm(1.3), Cm(9.5), Cm(9.5), Cm(3.6), Cm(3.3)]

    def fill(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT):
        cell.text = ''
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.space_after = Pt(0)
        style_run(p.add_run(str(text)), 10, bold)

    for group in data['groups']:
        table = doc.add_table(rows=0, cols=5)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        def add_row(values, bold=False, aligns=None, merge=False):
            row = table.add_row()
            for i, cell in enumerate(row.cells):
                cell.width = widths[i]
            if merge:
                merged = row.cells[0].merge(row.cells[4])
                fill(merged, values[0], bold, WD_ALIGN_PARAGRAPH.CENTER)
                return row
            for i, v in enumerate(values):
                fill(row.cells[i], v, bold, (aligns or [WD_ALIGN_PARAGRAPH.LEFT] * 5)[i])
            return row

        add_row([group['name']], True, merge=True)
        C, L, R = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT
        add_row(COLUMNS, True, [C, C, C, C, C])
        for r in group['rows']:
            add_row([r['no'], r['fio'], r['position'], r['salary_text'], r['hire_date']], False, [C, L, L, R, C])
        add_row(['', TOTAL_LABEL, group['total'], '', ''], True, [C, R, L, C, C])
        doc.add_paragraph().paragraph_format.space_after = Pt(2)

    total = doc.add_table(rows=1, cols=5)
    total.style = 'Table Grid'
    total.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, c in enumerate(total.rows[0].cells):
        c.width = widths[i]
    fill(total.rows[0].cells[1], TOTAL_LABEL, True, WD_ALIGN_PARAGRAPH.RIGHT)
    fill(total.rows[0].cells[2], data['total'], True)

    out = io.BytesIO()
    doc.save(out)
    from apps.core.translit import localize_docx
    resp = HttpResponse(localize_docx(out.getvalue()), content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    resp['Content-Disposition'] = f'attachment; filename="Shtat_jadvali_{timezone.now():%Y%m%d}.docx"'
    return resp


# ---------------------------------------------------------------- Excel
def export_staff_roster_to_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    data = build_staff_roster()
    wb = Workbook()
    ws = wb.active
    ws.title = "Shtat jadvali"
    thin = Side(style='thin', color='000000')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    bold = Font(name='Times New Roman', size=10, bold=True)
    normal = Font(name='Times New Roman', size=10)

    ws.merge_cells('A1:E1'); ws['A1'] = 'Xodimlar ro‘yxati'
    ws.merge_cells('A2:E2'); ws['A2'] = data['title']
    for ref in ('A1', 'A2'):
        ws[ref].font, ws[ref].alignment = bold, Alignment(horizontal='center')

    row = 4
    for group in data['groups']:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        ws.cell(row=row, column=1, value=group['name']).font = bold
        ws.cell(row=row, column=1).alignment = Alignment(horizontal='center')
        for c in range(1, 6):
            ws.cell(row=row, column=c).border = border
        row += 1
        for c, title in enumerate(COLUMNS, 1):
            cell = ws.cell(row=row, column=c, value=title)
            cell.font, cell.border = bold, border
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            cell.fill = PatternFill(start_color='F2F2F2', end_color='F2F2F2', fill_type='solid')
        row += 1
        for r in group['rows']:
            values = [r['no'], r['fio'], r['position'], r['salary'] if r['salary'] and r['salary'] > 0 else None, r['hire_date']]
            for c, v in enumerate(values, 1):
                cell = ws.cell(row=row, column=c, value=int(v) if c == 4 and v is not None else v)
                cell.font, cell.border = normal, border
                cell.alignment = Alignment(horizontal='center' if c in (1, 5) else ('right' if c == 4 else 'left'), vertical='center')
                if c == 4:
                    cell.number_format = '# ##0'
            row += 1
        for c, v in enumerate(['', TOTAL_LABEL, group['total'], '', ''], 1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.font, cell.border = bold, border
            cell.alignment = Alignment(horizontal='right' if c == 2 else 'left')
        row += 2

    for c, v in enumerate(['', TOTAL_LABEL, data['total'], '', ''], 1):
        cell = ws.cell(row=row, column=c, value=v)
        cell.font, cell.border = bold, border
        cell.alignment = Alignment(horizontal='right' if c == 2 else 'left')

    for col, width in zip('ABCDE', (6, 46, 46, 16, 14)):
        ws.column_dimensions[col].width = width
    ws.page_setup.orientation = 'landscape'

    out = io.BytesIO()
    wb.save(out)
    from apps.core.translit import localize_xlsx
    resp = HttpResponse(localize_xlsx(out.getvalue()), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="Shtat_jadvali_{timezone.now():%Y%m%d}.xlsx"'
    return resp
