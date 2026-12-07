"""Kadrlar tizimi uchun o'zbek tilidagi yordamchi funksiyalar."""

import datetime
from decimal import Decimal

# O'zbek tilida oylar nomlari (lotin)
UZBEK_MONTHS = {
    1: 'yanvar',
    2: 'fevral',
    3: 'mart',
    4: 'aprel',
    5: 'may',
    6: 'iyun',
    7: 'iyul',
    8: 'avgust',
    9: 'sentabr',
    10: 'oktabr',
    11: 'noyabr',
    12: 'dekabr',
}

def format_date_uz(date_val: datetime.date | datetime.datetime | None) -> str:
    """Sanani o'zbekcha formatga o'tkazish.
    Misol: 2026-09-21 -> '2026-yil 21-sentabr'
    """
    if not date_val:
        return ""
    if isinstance(date_val, datetime.datetime):
        date_val = date_val.date()
    month_name = UZBEK_MONTHS.get(date_val.month, "")
    return f"{date_val.year}-yil {date_val.day:02d}-{month_name}"

def format_fio_short(last_name: str, first_name: str, middle_name: str = "") -> str:
    """F.I.O. ni qisqartirilgan shaklga o'tkazish.
    Misol: 'Aliyev', 'Vali', 'G'aniyevich' -> 'Aliyev V.G'.'
    """
    last = (last_name or "").strip()
    first_initial = f"{first_name.strip()[:1].upper()}." if first_name else ""
    middle_initial = f"{middle_name.strip()[:1].upper()}." if middle_name else ""
    
    parts = [last, first_initial, middle_initial]
    return " ".join([p for p in parts if p])

def amount_to_words_uz(amount: int | float | Decimal) -> str:
    """Pul miqdorini o'zbek tilida so'z bilan yozish.
    Misol: 5000000 -> 'besh million'
    """
    if amount is None:
        return ""
    try:
        val = int(amount)
    except (ValueError, TypeError):
        return ""
    
    if val == 0:
        return "nol"
    
    if val < 0:
        return f"minus {amount_to_words_uz(abs(val))}"
    
    ones = {
        1: "bir", 2: "ikki", 3: "uch", 4: "to'rt", 5: "besh",
        6: "olti", 7: "yetti", 8: "sakkiz", 9: "to'qqiz"
    }
    tens = {
        10: "o'n", 20: "yigirma", 30: "o'ttiz", 40: "qirq", 50: "ellik",
        60: "oltmish", 70: "yetmish", 80: "sakson", 90: "to'qson"
    }
    scales = ["", "ming", "million", "milliard", "trillion"]
    
    def convert_chunk(n: int) -> list[str]:
        words = []
        hundreds = n // 100
        remainder = n % 100
        if hundreds > 0:
            words.append(ones[hundreds])
            words.append("yuz")
        
        ten = (remainder // 10) * 10
        one = remainder % 10
        if ten > 0:
            words.append(tens[ten])
        if one > 0:
            words.append(ones[one])
        return words

    chunks = []
    chunk_val = val
    scale_idx = 0
    while chunk_val > 0 and scale_idx < len(scales):
        chunk = chunk_val % 1000
        if chunk > 0:
            chunk_words = convert_chunk(chunk)
            if scale_idx > 0:
                chunk_words.append(scales[scale_idx])
            chunks = chunk_words + chunks
        chunk_val //= 1000
        scale_idx += 1

    return " ".join(chunks)

def assign_registry_number(employee) -> int:
    """Xodimga navbatdagi Ro'yxat nomerini beradi va CompanySettings'dagi
    hisoblagichni oshiradi (parallel so'rovlarda takrorlanmasligi uchun
    tranzaksiya va qatorni bloklash bilan)."""
    from django.db import transaction
    from apps.core.models import CompanySettings

    from apps.employees.models import Employee

    with transaction.atomic():
        cs = CompanySettings.objects.select_for_update().get(pk=CompanySettings.get_settings().pk)
        number = cs.next_registry_number
        # Ro'yxat nomeri xodimlar orasida takrorlanmas: band raqamlarni o'tkazib yuboramiz
        taken = set(Employee.all_objects.exclude(registry_number__isnull=True).values_list('registry_number', flat=True))
        while number in taken:
            number += 1
        cs.next_registry_number = number + 1
        cs.save(update_fields=['next_registry_number'])

    employee.registry_number = number
    return number


def format_currency_uz(amount: int | float | Decimal | None) -> str:
    """Pul miqdorini raqam va so'z bilan formatlash.
    Misol: 5000000 -> '5 000 000 (besh million) so'm'
    """
    if amount is None:
        return "0 (nol) so'm"
    try:
        val = int(amount)
    except (ValueError, TypeError):
        return f"{amount} so'm"
    
    formatted_num = f"{val:,}".replace(",", " ")
    words = amount_to_words_uz(val)
    return f"{formatted_num} ({words}) so'm"
