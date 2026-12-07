"""Xodimlarni Excel fayldan ommaviy yuklash (import) moduli."""

import io
from datetime import datetime, date
from django.db import transaction
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from .models import Employee

def generate_import_template():
    """Xodimlarni import qilish uchun namunaviy Excel shablonini generatsiya qiladi."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Shablon"

    headers = [
        "Familiya*", "Ism*", "Sharif", "Jinsi (Erkak/Ayol)*",
        "Tug'ilgan sana (KK.OO.YYYY)*", "Pasport seriya va raqam*",
        "PINFL (14 raqam)*", "Telefon", "Email", "Yashash manzili",
        "Ma'lumoti (Oliy/O'rta maxsus/O'rta)", "Mutaxassisligi"
    ]

    header_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='2563EB', end_color='2563EB', fill_type='solid')
    header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)

    ws.row_dimensions[1].height = 30
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align

    # Namunaviy satr
    sample = [
        "Karimov", "Sherzod", "Alisherovich", "Erkak",
        "15.05.1990", "AB1234567",
        "31505901234567", "+998901234567", "sherzod@example.com", "Toshkent sh., Chilonzor 9-uy",
        "Oliy", "Iqtisodchi"
    ]
    ws.row_dimensions[2].height = 22
    for col_idx, val in enumerate(sample, 1):
        cell = ws.cell(row=2, column=col_idx, value=val)
        cell.font = Font(name='Calibri', size=10, italic=True)

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 20

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()


def parse_date(date_val):
    """Har xil formatdagi sanani datetime.date ga aylantirish."""
    if not date_val:
        return None
    if isinstance(date_val, (datetime, date)):
        return date_val.date() if isinstance(date_val, datetime) else date_val
    s = str(date_val).strip()
    for fmt in ('%d.%m.%Y', '%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def import_employees_from_excel(file_obj):
    """
    Excel fayldan xodimlarni o'qiydi va bazaga qo'shadi.
    Natija: (muvaffaqiyatli_soni, xatolar_royxati)
    """
    wb = load_workbook(file_obj, data_only=True)
    ws = wb.active

    success_count = 0
    errors = []

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        return 0, ["Faylda ma'lumot satrlari topilmadi."]

    # 1-satr sarlavha, 2-satrdan boshlab o'qiladi
    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not any(row):
            continue

        last_name = str(row[0] or '').strip()
        first_name = str(row[1] or '').strip()
        middle_name = str(row[2] or '').strip() if len(row) > 2 and row[2] else ''
        gender_raw = str(row[3] or '').strip().upper() if len(row) > 3 and row[3] else 'M'
        birth_date_raw = row[4] if len(row) > 4 else None
        passport = str(row[5] or '').strip().upper() if len(row) > 5 and row[5] else ''
        pinfl = str(row[6] or '').strip() if len(row) > 6 and row[6] else ''
        phone = str(row[7] or '').strip() if len(row) > 7 and row[7] else ''
        email = str(row[8] or '').strip() if len(row) > 8 and row[8] else ''
        address = str(row[9] or '').strip() if len(row) > 9 and row[9] else ''
        education_raw = str(row[10] or '').strip() if len(row) > 10 and row[10] else ''
        specialty = str(row[11] or '').strip() if len(row) > 11 and row[11] else ''

        if not last_name or not first_name:
            errors.append(f"Satr {row_idx}: Familiya va Ism majburiy.")
            continue

        gender = 'MALE' if ('ERK' in gender_raw or gender_raw in ['M', 'MALE']) else 'FEMALE'
        birth_date = parse_date(birth_date_raw)
        if not birth_date:
            errors.append(f"Satr {row_idx} ({last_name} {first_name}): Tug'ilgan sana noto'g'ri ko'rsatilgan.")
            continue

        if not passport:
            errors.append(f"Satr {row_idx} ({last_name} {first_name}): Pasport ma'lumoti kiritilmagan.")
            continue

        if not pinfl or len(pinfl) != 14 or not pinfl.isdigit():
            errors.append(f"Satr {row_idx} ({last_name} {first_name}): JShShIR (PINFL) 14 ta raqam bo'lishi kerak.")
            continue

        if Employee.objects.filter(pinfl=pinfl).exists():
            errors.append(f"Satr {row_idx} ({last_name} {first_name}): PINFL ({pinfl}) tizimda allaqachon mavjud.")
            continue

        # Ma'lumot darajasi moslash
        edu_map = {
            'oliy': 'BACHELOR',
            'bakalavr': 'BACHELOR',
            'magistr': 'MASTER',
            'o\'rta maxsus': 'SPECIALIZED',
            'o\'rta-maxsus': 'SPECIALIZED',
            'kasb': 'SPECIALIZED',
            'o\'rta': 'SECONDARY'
        }
        edu_val = 'OTHER'
        for k, v in edu_map.items():
            if k in education_raw.lower():
                edu_val = v
                break

        try:
            with transaction.atomic():
                emp = Employee(
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    gender=gender,
                    birth_date=birth_date,
                    passport_series_number=passport,
                    pinfl=pinfl,
                    phone=phone or "+998000000000",
                    email=email,
                    address_residential=address or "Kiritilmagan",
                    education=edu_val,
                    specialty=specialty,
                    hire_date=date.today(),
                    status='ACTIVE'
                )
                emp.save()
                success_count += 1
        except Exception as e:
            errors.append(f"Satr {row_idx} ({last_name} {first_name}): Saqlashda xatolik: {str(e)}")

    return success_count, errors
