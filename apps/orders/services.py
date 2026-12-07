"""Buyruqlar, shartnomalar va yo'riqnomalar uchun Word (.docx) generatsiya qilish xizmati.

Universal Hybrid Renderer:
  1) docxtpl (Jinja2) orqali render qiladi
  2) Agar Jinja2 teglar yo'q yoki xato bo'lsa → python-docx orqali 
     barcha paragraf va jadval katakchalarida matnni almashtiradi
  3) Har doim fallback sifatida standart blankani yaratadi
"""

import datetime
from decimal import Decimal
import io
import os
import re
import copy
import logging
from django.conf import settings
from django.core.files.base import ContentFile
from docxtpl import DocxTemplate
import docx
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from lxml import etree

from apps.core.models import DocumentTemplate
from apps.core.utils import format_date_uz, amount_to_words_uz, format_currency_uz, format_fio_short
from apps.core.translit import localize_docx
from .models import Order

logger = logging.getLogger(__name__)


# =============================================================================
#  UNIVERSAL HYBRID RENDERER
# =============================================================================

def _has_jinja2_tags(file_path):
    """Fayl ichida {{ }} yoki {% %} teglar borligini tekshiradi (Word XML dan)."""
    try:
        doc = docx.Document(file_path)
        for para in doc.paragraphs:
            text = para.text
            if '{{' in text or '{%' in text:
                return True
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        if '{{' in para.text or '{%' in para.text:
                            return True
        return False
    except Exception:
        return False


def _merge_broken_runs(paragraph):
    """Word formatlash sababli bo'lingan {{ va }} larni birlashtirib, 
    Jinja2 teglarini to'g'rilaydi.
    
    Masalan: Run1='{{', Run2='employee', Run3='_full_name', Run4='}}' 
    -> bitta Run: '{{employee_full_name}}'
    """
    runs = paragraph.runs
    if not runs:
        return
    
    full_text = ''.join(r.text for r in runs)
    if '{{' not in full_text and '{%' not in full_text:
        return
    
    # Agar bo'lingan teglar bor bo'lsa, barcha run larni birlashtirish
    if len(runs) > 1:
        # Birinchi run ga to'liq matnni berish
        first_run = runs[0]
        first_run.text = full_text
        # Qolgan run larni tozalash
        for r in runs[1:]:
            r.text = ''


def _fix_jinja2_tags_in_doc(doc):
    """Hujjatdagi barcha paragraflarda bo'lingan Jinja2 teglarini tuzatadi."""
    for para in doc.paragraphs:
        _merge_broken_runs(para)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    _merge_broken_runs(para)


def _build_synonym_map(context):
    """Berilgan kontekstdan barcha mumkin bo'lgan sinonim kalitlar lug'atini yaratadi.
    
    Masalan: 'employee_full_name' -> 'Aliyev Vali G'aniyevich'
    Sinonimlar: 'fio', 'FIO', 'F.I.O', 'xodim_fio', 'Xodim F.I.O', 'full_name', 'employee_name',
                'ism_familiya', 'ism familya', '[F.I.O]', '[Xodim]' va h.k.
    """
    syn_map = {}
    
    # Asosiy kontekstni to'g'ridan-to'g'ri qo'shish
    for key, val in context.items():
        if val and str(val).strip() and str(val).strip() not in ('—', ''):
            syn_map[key] = str(val)
            # {{ key }} format
            syn_map['{{ ' + key + ' }}'] = str(val)
            syn_map['{{' + key + '}}'] = str(val)
    
    # FIO sinonim kalitlari
    fio = context.get('employee_full_name', '')
    if fio and fio.strip() and '___' not in fio:
        fio_keys = [
            '[F.I.O]', '[FIO]', '[F.I.Sh]', '[FISH]', '[Xodim F.I.O]', '[Xodim FIO]',
            '[Xodim F.I.Sh]', '[xodim]', '[XODIM]', '{FIO}', '{F.I.O}', '{fio}',
            '{{FIO}}', '{{fio}}', '{{F.I.O}}', '{{fish}}', '{{FISH}}',
            '{{xodim_fio}}', '{{xodim_nomi}}', '{{xodim}}',
            '{{employee_name}}', '{{employee_full_name}}', '{{full_name}}',
            '{{ FIO }}', '{{ fio }}', '{{ F.I.O }}',
            '{{ employee_full_name }}', '{{ full_name }}', '{{ employee_name }}',
            '{{ xodim_fio }}', '{{ xodim_nomi }}', '{{ xodim }}',
        ]
        for k in fio_keys:
            syn_map[k] = fio
    
    short_name = context.get('employee_short_name', '')
    if short_name and short_name.strip() and '___' not in short_name:
        short_keys = [
            '[F.I.O qisqa]', '[FIO qisqa]', '{{employee_short_name}}', '{{short_name}}',
            '{{ employee_short_name }}', '{{ short_name }}',
        ]
        for k in short_keys:
            syn_map[k] = short_name

    # Sana sinonim kalitlari
    for date_key in ['order_date', 'contract_date', 'start_date', 'end_date', 'hire_date']:
        date_val = context.get(date_key, '')
        if date_val and date_val.strip():
            bracket_names = {
                'order_date': ['[Buyruq sana]', '[buyruq_sana]', '[SANA]', '[sana]'],
                'contract_date': ['[Shartnoma sana]', '[shartnoma_sana]', '[SANA]'],
                'start_date': ['[Boshlanish sana]', '[boshlanish_sana]'],
                'end_date': ['[Tugash sana]', '[tugash_sana]'],
                'hire_date': ['[Ishga qabul sana]', '[ishga_qabul_sana]'],
            }
            jinja_names = {
                'order_date': ['sana', 'buyruq_sana', 'order_date'],
                'contract_date': ['sana', 'shartnoma_sana', 'contract_date'],
                'start_date': ['boshlanish_sana', 'start_date'],
                'end_date': ['tugash_sana', 'end_date'],
                'hire_date': ['ishga_qabul_sana', 'hire_date'],
            }
            for bk in bracket_names.get(date_key, []):
                syn_map[bk] = date_val
            for jk in jinja_names.get(date_key, []):
                syn_map['{{' + jk + '}}'] = date_val
                syn_map['{{ ' + jk + ' }}'] = date_val

    # Lavozim sinonim kalitlari
    pos = context.get('position', '')
    if pos and pos.strip() and '___' not in pos:
        pos_keys = [
            '[Lavozim]', '[lavozim]', '[LAVOZIM]',
            '{{lavozim}}', '{{position}}', '{{ lavozim }}', '{{ position }}',
        ]
        for k in pos_keys:
            syn_map[k] = pos

    # Bo'lim sinonim kalitlari
    dept = context.get('department', '')
    if dept and dept.strip() and '___' not in dept:
        dept_keys = [
            '[Bo\'lim]', '[bolim]', '[BOLIM]', '[Bo`lim]',
            '{{bolim}}', '{{department}}', '{{ bolim }}', '{{ department }}',
        ]
        for k in dept_keys:
            syn_map[k] = dept

    # Buyruq raqami
    order_num = context.get('order_number', '')
    if order_num and order_num.strip() and '___' not in order_num:
        num_keys = [
            '[Buyruq raqam]', '[buyruq_raqam]', '[RAQAM]', '[raqam]',
            '{{buyruq_raqam}}', '{{order_number}}', '{{raqam}}',
            '{{ buyruq_raqam }}', '{{ order_number }}', '{{ raqam }}',
        ]
        for k in num_keys:
            syn_map[k] = order_num

    # Maosh
    salary = context.get('salary', '')
    if salary and salary.strip():
        sal_keys = [
            '[Maosh]', '[maosh]', '[MAOSH]', '[Oylik]', '[oylik]',
            '{{maosh}}', '{{salary}}', '{{oylik}}',
            '{{ maosh }}', '{{ salary }}', '{{ oylik }}',
        ]
        for k in sal_keys:
            syn_map[k] = salary

    salary_words = context.get('salary_words', context.get('salary_in_words', ''))
    if salary_words and salary_words.strip():
        sw_keys = [
            '[Maosh so\'z]', '{{salary_words}}', '{{salary_in_words}}',
            '{{ salary_words }}', '{{ salary_in_words }}',
        ]
        for k in sw_keys:
            syn_map[k] = salary_words

    # Pasport
    passport = context.get('passport', '')
    if passport and passport.strip() and '___' not in passport:
        pass_keys = [
            '[Pasport]', '[pasport]', '[PASPORT]',
            '{{pasport}}', '{{passport}}', '{{ pasport }}', '{{ passport }}',
        ]
        for k in pass_keys:
            syn_map[k] = passport

    # PINFL / JShShIR
    pinfl = context.get('pinfl', '')
    if pinfl and pinfl.strip() and '___' not in pinfl:
        pinfl_keys = [
            '[PINFL]', '[pinfl]', '[JShShIR]', '[JSHSHIR]', '[jshshir]',
            '{{pinfl}}', '{{jshshir}}', '{{ pinfl }}', '{{ jshshir }}',
        ]
        for k in pinfl_keys:
            syn_map[k] = pinfl

    # Tabel raqami
    tabel = context.get('tabel_number', '')
    if tabel and tabel.strip() and '___' not in tabel:
        tabel_keys = [
            '[Tabel]', '[tabel_raqam]', '{{tabel_number}}', '{{tabel_raqam}}',
            '{{ tabel_number }}', '{{ tabel_raqam }}',
        ]
        for k in tabel_keys:
            syn_map[k] = tabel

    # Ro'yxat nomeri
    registry = context.get('registry_number', '')
    if registry and str(registry).strip() and '___' not in str(registry):
        registry_keys = [
            '[Ro\'yxat nomeri]', '[royxat_nomeri]', '[RO\'YXAT NOMERI]',
            '{{registry_number}}', '{{royxat_nomeri}}',
            '{{ registry_number }}', '{{ royxat_nomeri }}',
        ]
        for k in registry_keys:
            syn_map[k] = str(registry)

    # Telefon
    phone = context.get('phone', '')
    if phone and phone.strip():
        phone_keys = [
            '[Telefon]', '[telefon]', '{{phone}}', '{{telefon}}',
            '{{ phone }}', '{{ telefon }}',
        ]
        for k in phone_keys:
            syn_map[k] = phone

    # Manzil
    address = context.get('address', context.get('address_residential', ''))
    if address and address.strip() and address != '—':
        addr_keys = [
            '[Manzil]', '[manzil]', '{{address}}', '{{manzil}}',
            '{{ address }}', '{{ manzil }}',
        ]
        for k in addr_keys:
            syn_map[k] = address

    # Tashkilot nomi
    org = context.get('org_name', '')
    if org and org.strip():
        org_keys = [
            '[Tashkilot]', '[tashkilot]', '[ORG_NAME]',
            '{{org_name}}', '{{tashkilot}}', '{{ org_name }}', '{{ tashkilot }}',
        ]
        for k in org_keys:
            syn_map[k] = org

    # Rahbar
    leader = context.get('org_leader_title', '')
    if leader and leader.strip():
        leader_keys = [
            '[Rahbar]', '[rahbar]', '{{org_leader_title}}', '{{rahbar}}',
            '{{ org_leader_title }}', '{{ rahbar }}',
        ]
        for k in leader_keys:
            syn_map[k] = leader

    # Shartnoma raqami
    contract_num = context.get('contract_number', '')
    if contract_num and str(contract_num).strip():
        cn_keys = [
            '[Shartnoma raqam]', '[shartnoma_raqam]',
            '{{contract_number}}', '{{shartnoma_raqam}}',
            '{{ contract_number }}', '{{ shartnoma_raqam }}',
        ]
        for k in cn_keys:
            syn_map[k] = str(contract_num)

    # Stavka (rate)
    rate = context.get('rate', '')
    if rate and rate.strip():
        rate_keys = ['{{rate}}', '{{stavka}}', '{{ rate }}', '{{ stavka }}', '[Stavka]']
        for k in rate_keys:
            syn_map[k] = rate

    # Sinov muddati
    prob = context.get('probation_months', '')
    if prob is not None and str(prob).strip():
        prob_keys = [
            '{{probation_months}}', '{{sinov_muddati}}',
            '{{ probation_months }}', '{{ sinov_muddati }}',
            '[Sinov muddati]',
        ]
        for k in prob_keys:
            syn_map[k] = str(prob)

    # Ish vaqti
    wh = context.get('working_hours', '')
    if wh and wh.strip():
        wh_keys = [
            '{{working_hours}}', '{{ish_vaqti}}',
            '{{ working_hours }}', '{{ ish_vaqti }}',
            '[Ish vaqti]',
        ]
        for k in wh_keys:
            syn_map[k] = wh

    # Ta'til kunlari
    vd = context.get('vacation_days', '')
    if vd is not None and str(vd).strip():
        vd_keys = [
            '{{vacation_days}}', '{{tatil_kunlari}}',
            '{{ vacation_days }}', '{{ tatil_kunlari }}',
            '[Ta\'til kunlari]',
        ]
        for k in vd_keys:
            syn_map[k] = str(vd)

    # Shartnoma turi
    ct = context.get('contract_type_display', '')
    if ct and ct.strip():
        ct_keys = [
            '{{contract_type_display}}', '{{shartnoma_turi}}',
            '{{ contract_type_display }}', '{{ shartnoma_turi }}',
            '[Shartnoma turi]',
        ]
        for k in ct_keys:
            syn_map[k] = ct

    return syn_map


def _replace_text_in_paragraph(paragraph, replacements):
    """Bitta paragraf ichidagi matndagi barcha topilgan kalitlarni almashtiradi.
    Run formatlashni saqlagan holda."""
    full_text = paragraph.text
    if not full_text or not full_text.strip():
        return False
    
    changed = False
    for search_str, replace_str in replacements.items():
        if search_str in full_text:
            changed = True
            full_text = full_text.replace(search_str, replace_str)
    
    if not changed:
        return False
    
    # Run larni qayta yozish (formatlashni saqlab)
    runs = paragraph.runs
    if runs:
        # Birinchi run ga yangi matnni yozish, qolganlarini tozalash
        first_run_format = runs[0].font
        runs[0].text = full_text
        for r in runs[1:]:
            r.text = ''
    
    return True


def _replace_text_in_doc(doc, replacements):
    """Hujjatdagi barcha paragraflar va jadval katakchalarida matnlarni almashtiradi."""
    any_changed = False
    
    # Paragraflarda
    for para in doc.paragraphs:
        if _replace_text_in_paragraph(para, replacements):
            any_changed = True
    
    # Jadvallarda
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    if _replace_text_in_paragraph(para, replacements):
                        any_changed = True
    
    # Header va Footer larda
    for section in doc.sections:
        if section.header:
            for para in section.header.paragraphs:
                if _replace_text_in_paragraph(para, replacements):
                    any_changed = True
        if section.footer:
            for para in section.footer.paragraphs:
                if _replace_text_in_paragraph(para, replacements):
                    any_changed = True
    
    return any_changed


def render_docx_hybrid(template_path, context):
    """Universal Hybrid Docx Renderer.
    
    1-usul: docxtpl (Jinja2) bilan render qilishga harakat qiladi
    2-usul: Agar Jinja2 teglar yo'q yoki xato bo'lsa, python-docx bilan 
            barcha sinonim placeholder larni to'g'ridan-to'g'ri almashtiradi
    
    Returns: bytes (docx fayl) yoki None (agar hech narsa ishlamasa)
    """
    if not template_path or not os.path.exists(template_path):
        return None

    # Sinonim lug'atni tayyorlash
    syn_map = _build_synonym_map(context)
    
    # ========== GIBRID ZANJIR (docxtpl + python-docx) ==========
    has_jinja = _has_jinja2_tags(template_path)
    current_bytes = None

    # 1-QADAM: docxtpl (Jinja2) render (agar teglar bo'lsa)
    if has_jinja:
        try:
            tpl = DocxTemplate(template_path)
            tpl.render(context)
            out = io.BytesIO()
            tpl.save(out)
            current_bytes = out.getvalue()
            logger.info(f"docxtpl bosqichi muvaffaqiyatli: {template_path}")
        except Exception as e:
            logger.warning(f"docxtpl render xatosi: {template_path}: {e}")
            current_bytes = None

    # 2-QADAM: python-docx bilan qolgan barcha [F.I.O], [Sana] va h.k. placeholderlarni almashtirish
    try:
        if current_bytes:
            doc = docx.Document(io.BytesIO(current_bytes))
        else:
            doc = docx.Document(template_path)

        changed = _replace_text_in_doc(doc, syn_map)
        if changed or current_bytes:
            out = io.BytesIO()
            doc.save(out)
            return out.getvalue()
        else:
            logger.warning(f"Shablonda hech qanday o'zgaruvchi topilmadi: {template_path}")
            return None
    except Exception as e:
        logger.error(f"python-docx almashtirish xatosi: {template_path}: {e}")
        return current_bytes


# =============================================================================
#  KONTEKST YARATUVCHILAR
# =============================================================================

def _clean_article(article):
    return re.sub(r'\s*\[[^\]]*\]\s*$', '', article or '').strip()


_DEFAULT_160 = ("xodimning tashabbusiga ko‘ra, O‘zbekiston Respublikasi Mehnat kodeksining "
                "160-moddasini to‘rtinchi qismiga asosan")


def _add_months(d, months):
    """Sanaga oy qo'shadi (kun oy uzunligiga moslanadi)."""
    import calendar
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    return d.replace(year=year, month=month + 1, day=min(d.day, calendar.monthrange(year, month + 1)[1]))


def months_between(start, end):
    """Ikki sana orasidagi oylar soni (kasr bilan): to'liq oylar + qolgan kunlar/30."""
    if end <= start:
        return Decimal('0')
    months = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        months -= 1
    anchor = _add_months(start, months)
    remainder = min((end - anchor).days, 30)
    return Decimal(months) + Decimal(remainder) / Decimal(30)


def leave_compensation_text(emp, work_start, dismissal_date):
    """172-modda bo'yicha foydalanilmagan ta'til kompensatsiyasi matni: "(12.05.2025-10.06.2025  2 kun)".
    Hisob: ishlangan oylar soni x 1,75 kun (21 kun / 12 oy). Hisob boshi:
      - xodim hali haq to'lanadigan mehnat ta'tiliga chiqmagan bo'lsa — ishga olingan sana;
      - chiqqan bo'lsa — oxirgi ta'til tugagan sana (undan keyingi davr).
    Natija kunlarga yaxlitlanadi (0,5 va undan yuqori — yuqoriga)."""
    from decimal import ROUND_HALF_UP
    if not emp or not work_start or not dismissal_date:
        return ""
    start = work_start
    last_leave = next((o for o in Order.objects.filter(employee=emp, order_type='LEAVE', status='APPROVED', start_date__lte=dismissal_date)
                       .order_by('-start_date', '-id') if (o.extra_data or {}).get('leave_type') != 'UNPAID'), None)
    if last_leave:
        leave_end = last_leave.end_date or last_leave.start_date
        if leave_end and leave_end > start:
            start = leave_end
    months = months_between(start, dismissal_date)
    days = int((months * Decimal('1.75')).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    if days <= 0:
        return ""
    return f"({start:%d.%m.%Y}-{dismissal_date:%d.%m.%Y}  {days} kun)"


_GENERIC_REASONS = {'boshqa', 'boshqa sabab', '-', '—', 'yoq', "yo'q"}


def _reason_text(extra):
    reason = (extra.get('dismissal_reason') or '').strip()
    return '' if reason.lower() in _GENERIC_REASONS else reason


def _article_number(text):
    m = re.search(r'(?<!\d)(\d{2,3})\s*-', text or '') or re.match(r'\s*(\d{2,3})', text or '')
    return int(m.group(1)) if m else None


def _dismissal_kind(extra, basis=''):
    """Bo'shatish asosini aniqlaydi: ('160', None) — xodim tashabbusi (qog'ozdagi odatiy ibora);
    ('article', son) — boshqa modda; ('text', None) — modda ko'rsatilmagan, faqat matnli sabab.
    Sababda modda bo'lmasa (yoki "0" kabi noto'g'ri bo'lsa), «Buyruq asosi»da yozilgan modda olinadi."""
    article = _clean_article(extra.get('labor_code_article'))
    reason = _reason_text(extra)
    m = re.match(r'\s*(\d{2,3})', article)
    number = int(m.group(1)) if m else None      # "0", "00" kabi noto'g'ri qiymatlar modda hisoblanmaydi
    if number is None and basis and 'modda' in basis.lower():
        number = _article_number(basis)
    if number == 160 or (number is None and not reason):
        return '160', None
    if number is not None:
        return 'article', number
    return 'text', None


def _dismissal_clause(extra, basis=''):
    """Buyruqdagi sabab iborasi. Xodim tashabbusi (160-modda) — qog'ozdagi odatiy ibora; boshqa sabab — o'z moddasi bilan."""
    kind, number = _dismissal_kind(extra, basis)
    if kind == '160':
        return _DEFAULT_160
    reason = _reason_text(extra)
    reason = reason[:1].lower() + reason[1:]
    if kind == 'article':
        article = _clean_article(extra.get('labor_code_article'))
        if not re.match(r'\s*\d{2,3}', article):
            article = f"{number}-moddasi"
        lead = f"{reason}, " if reason else ""
        return f"{lead}O‘zbekiston Respublikasi Mehnat kodeksining {article} asosida"
    return f"{reason} asosida"


def _dismissal_articles(extra, basis=''):
    """ASOS qatoridagi moddalar: "160-, 172-moddalari" (xodim tashabbusi), "161-, 172-moddalari" yoki faqat "172-moddasi"."""
    kind, number = _dismissal_kind(extra, basis)
    if kind == '160':
        number = 160
    if number is None or number == 172:
        return "172-moddasi"
    return f"{number}-, 172-moddalari"


def _dismissal_asos_tail(extra, initial_surname, basis):
    """ASOS qatori oxiri: xodim tashabbusi bo'lsa — ", F.Familiyaning arizasi"; boshqa asosda — buyruq asosi (bo'lsa)."""
    kind, number = _dismissal_kind(extra, basis)
    if kind == '160' or number == 157:
        return f", {initial_surname}ning arizasi" if initial_surname else ""
    basis = (basis or '').strip()
    if 'modda' in basis.lower():         # moddalar ASOS qatorida allaqachon bor — takrorlanmaydi
        return ""
    return f", {basis}" if basis else ""


def _fmt_rate(rate):
    """Stavkani qog'ozdagi ko'rinishda qaytaradi: 1.00 -> "1,0", 0.50 -> "0,5", 0.25 -> "0,25"."""
    try:
        r = Decimal(str(rate)).normalize()
    except Exception:
        return "1,0"
    txt = format(r, 'f')
    if '.' not in txt:
        txt += '.0'
    return txt.replace('.', ',')


def _blank_if_placeholder(value, blank="_______________"):
    """Import paytida qo'yilgan "Kiritilmagan" kabi to'ldiruvchi so'zni hujjatda bo'sh chiziq bilan almashtiradi."""
    return blank if not value or str(value).strip().lower() == 'kiritilmagan' else value


def _employment_for_order(emp, order):
    """Buyruq tegishli bo'lgan mehnat munosabati: avval hozirgi faol, bo'lmasa — buyruq sanasida kuchda
    bo'lgan (yoki shu sanadan boshlangan) oxirgi mehnat munosabati. Tarixiy (bo'shatilgan) xodimlar uchun ham ishlaydi."""
    if not emp:
        return None
    date = order.start_date or order.order_date
    employments = list(emp.employments.all().order_by('-start_date'))
    if order.order_type == 'HIRE' and date:
        exact = next((e for e in employments if e.start_date == date), None)
        if exact:
            return exact
    curr = emp.current_employment
    if curr and (order.order_type != 'HIRE' or not date or curr.start_date <= date):
        return curr
    if date:
        started = [e for e in employments if e.start_date <= date]
        if started:
            return started[0]
    return employments[0] if employments else None


def leave_work_year_dates(emp, start):
    """Har yilgi ta'til qaysi ish yili uchun berilayotganini (boshlanish, tugash) sanalari sifatida qaytaradi.
    Qog'ozdagi amaliyot: xodimning 1-ta'tili — 1-ish yili uchun, 2-si — 2-ish yili uchun va h.k.
    (ish yili ishga qabul sanasidan boshlanadi). Aniqlab bo'lmasa None."""
    if not emp or not emp.hire_date or not start:
        return None
    previous = sum(1 for o in Order.objects.filter(employee=emp, order_type='LEAVE', status='APPROVED', start_date__lt=start)
                   if (o.extra_data or {}).get('leave_type') != 'UNPAID')
    hire = emp.hire_date
    try:
        begin = hire.replace(year=hire.year + previous)
        return begin, begin.replace(year=begin.year + 1)
    except ValueError:  # 29-fevral
        return None


def _leave_work_year(emp, start):
    """Har yilgi ta'til qaysi ish yili uchun berilayotganini matn qilib qaytaradi:
    masalan "2025-yil 12-maydan 2026-yil 12-maygacha"."""
    dates = leave_work_year_dates(emp, start)
    if not dates:
        return ""
    return f"{format_date_uz(dates[0])}dan {format_date_uz(dates[1])}gacha"


def get_order_context(order):
    """Buyruq uchun shablon kontekstini tayyorlaydi."""
    emp = order.employee
    curr = _employment_for_order(emp, order)

    # Shartnoma ma'lumotlarini aniqlash (aynan shu mehnat munosabatiga tegishli shartnoma, bo'lmasa — oxirgisi)
    contract = None
    if emp:
        if curr:
            contract = emp.contracts.filter(employment=curr).first()
        contract = contract or emp.contracts.order_by('-id').first()
    
    contract_number = ""
    contract_date = ""
    if contract:
        contract_number = contract.contract_number or ""
        contract_date = format_date_uz(contract.contract_date)
    elif hasattr(order, 'extra_data') and order.extra_data and order.extra_data.get('contract_number'):
        contract_number = str(order.extra_data.get('contract_number'))
        contract_date = format_date_uz(order.order_date)
    else:
        # Standart holatda buyruq raqamiga mos shartnoma raqami
        num_clean = "".join(c for c in (order.order_number or "01") if c.isdigit()) or "01"
        year_short = str(order.order_date.year)[-2:] if order.order_date else "26"
        contract_number = f"{num_clean}/{year_short}"
        contract_date = format_date_uz(order.order_date) if order.order_date else ""

    # Tashkilot sozlamalarini olish
    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()

    extra = order.extra_data or {}

    context = {
        'order_type': order.order_type,
        'org_name': cs.org_name,
        'org_leader_title': cs.org_leader_title,
        'leader_name': cs.leader_short_name,
        'leader_surname': cs.leader_short_name.split()[0] if cs.leader_short_name else "A'zamov",
        'leader_initials': ' '.join(cs.leader_short_name.split()[1:]) if len(cs.leader_short_name.split()) > 1 else "B.A.",
        'leader_full_name': cs.leader_full_name,
        'deputy_leader_title': cs.deputy_leader_title,
        'deputy_leader_full_name': cs.deputy_leader_full_name,
        'deputy_leader_short_name': cs.deputy_leader_short_name,
        'org_address': cs.address,
        'org_city': cs.city,
        'order_number': order.order_number or "1",
        'order_date': format_date_uz(order.order_date) if order.order_date else "",
        'order_date_raw': order.order_date.strftime('%d.%m.%Y') if order.order_date else "",
        'order_type_display': order.get_order_type_display(),
        'basis': order.basis or "",
        'content': extra.get('content', order.basis) if extra else (order.basis or ""),
        'start_date': format_date_uz(order.start_date) if order.start_date else format_date_uz(order.order_date),
        'end_date': format_date_uz(order.end_date) if order.end_date else "",
        'salary': format_currency_uz(extra.get('salary')) if extra.get('salary') else "",
        'salary_in_words': amount_to_words_uz(extra.get('salary')) if extra.get('salary') else "",
        'contract_number': contract_number,
        'contract_date': contract_date,
        # Ishdan bo'shatish
        'dismissal_reason': extra.get('dismissal_reason', ''),
        'labor_code_article': extra.get('labor_code_article', ''),
        'old_position': extra.get('old_position', ''),
        'old_department': extra.get('old_department', ''),
        # Ta'til
        'leave_type_display': extra.get('leave_type_display', "Ish haqi saqlangan holda"),
        'leave_type': extra.get('leave_type', 'PAID'),
        # Maosh o'zgartirish
        'new_salary_display': format_currency_uz(extra.get('new_salary')) if extra.get('new_salary') else "",
        # Ishdan bo'shatish: sana va 172-modda bo'yicha kompensatsiya izohi ("(12.05.2025-10.06.2025  2 kun)")
        'dismissal_date': format_date_uz(order.end_date or order.order_date) if order.order_date else "",
        'compensation_text': extra.get('compensation_text') or (
            leave_compensation_text(emp, curr.start_date if curr else (emp.hire_date if emp else None), order.end_date or order.order_date)
            if order.order_type == Order.OrderType.DISMISSAL else ''),
        'dismissal_clause': _dismissal_clause(extra, order.basis),
        'dismissal_articles': _dismissal_articles(extra, order.basis),
        # Har yilgi ta'til: ish yili, kunlar soni va ishga chiqish sanasi
        'leave_work_year': extra.get('leave_work_year') or _leave_work_year(emp, order.start_date),
        'leave_days': str(extra.get('leave_days') or (
            (order.end_date - order.start_date).days + 1 if order.start_date and order.end_date else '')),
        'return_date': format_date_uz(order.end_date + datetime.timedelta(days=1)) if order.end_date else "",
    }

    if emp:
        context.update({
            'employee_full_name': emp.full_name,
            'employee_full_name_upper': emp.full_name.upper(),
            'employee_short_name': emp.short_name,
            'employee_initial_surname': f"{emp.first_name[:1].upper()}.{emp.last_name}" if emp.first_name else emp.last_name,
            'employee_last_name': emp.last_name,
            'tabel_number': emp.tabel_number,
            'registry_number': str(extra.get('registry_number') or emp.registry_number or ""),
            'passport': emp.passport_series_number,
            'pinfl': emp.pinfl,
            'phone': _blank_if_placeholder(emp.phone, ""),
            'address': _blank_if_placeholder(emp.address_residential, ""),
        })
    else:
        context.update({
            'employee_full_name': "________________________",
            'employee_full_name_upper': "________________________",
            'employee_short_name': "___________",
            'employee_initial_surname': "___________",
            'employee_last_name': "___________",
            'tabel_number': "______",
            'registry_number': "______",
            'passport': "_________",
            'pinfl': "______________",
            'phone': "",
            'address': "",
        })

    context['dismissal_asos_tail'] = _dismissal_asos_tail(extra, context.get('employee_initial_surname', ''), order.basis)

    if order.order_type == Order.OrderType.DISMISSAL and (extra.get('old_position') or extra.get('old_department')):
        # Ishdan bo'shatishda "hozirgi" lavozim allaqachon tugatilgan bo'lishi mumkin —
        # buyruq chiqarilgan paytda saqlab qo'yilgan (eski) lavozim/bo'lim ko'rsatiladi.
        context.update({
            'position': extra.get('old_position') or "________________________",
            'department': extra.get('old_department') or "________________________",
            'rate': _fmt_rate(curr.rate) if curr else "1,0",
        })
    elif order.order_type == Order.OrderType.TRANSFER and extra.get('new_position'):
        # O'tkazish buyrug'ida YANGI lavozim/bo'lim ko'rsatiladi (hujjat hali
        # generatsiya qilinayotganda xodim eski lavozimda bo'lishi mumkin).
        context.update({
            'position': extra.get('new_position'),
            'department': extra.get('new_department') or "________________________",
            'rate': _fmt_rate(curr.rate) if curr else "1,0",
        })
    elif curr:
        context.update({
            'position': curr.position.title,
            'department': curr.department.name,
            'rate': _fmt_rate(curr.rate),
        })
    else:
        context.update({
            'position': "________________________",
            'department': "________________________",
            'rate': "1,0",
        })

    return context


# =============================================================================
#  STANDART BLANKALAR (fallback - shablon yo'q bo'lsa)
# =============================================================================

def _add_logo_if_exists(doc):
    """Agar Sozlamalarda tashkilot logotipi yuklangan bo'lsa, uni hujjat boshiga
    (markazlashtirilgan holda) qo'shadi."""
    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()
    if cs.logo and os.path.exists(cs.logo.path):
        try:
            doc.add_picture(cs.logo.path, height=Inches(0.7))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        except Exception:
            logger.warning("Logotipni hujjatga qo'shishda xatolik", exc_info=True)


def _build_order_body_text(context):
    """Buyruq turiga qarab standart blankadagi asosiy band matnini tuzadi.
    Xodim F.I.O (bold run) dan keyin qo'yiladigan matn qismi."""
    order_type = context.get('order_type', 'HIRE')

    if order_type == 'DISMISSAL':
        comp = f" {context['compensation_text']}" if context.get('compensation_text') else ""
        return (
            f" – {str(context['position']).lower()} bilan tuzilgan mehnat shartnomasi {context['dismissal_clause']} "
            f"{context['dismissal_date']} kunidan bekor qilinsin.\n"
            f"Hisobxona O‘zbekiston Respublikasi Mehnat kodeksining 172-moddasiga binoan "
            f"{(context.get('employee_initial_surname') + 'ning') if context.get('employee_initial_surname') else 'xodimning'} foydalanilmagan "
            f"barcha yillik asosiy va qo‘shimcha ta’tillari uchun pullik kompensatsiya to‘lash va u bilan to‘liq "
            f"hisob-kitob ishlarini amalga oshirsin.{comp}"
        )

    if order_type == 'LEAVE':
        position = str(context.get('position') or '').lower()
        if context.get('leave_type') == 'UNPAID' or 'saqlanmagan' in str(context.get('leave_type_display', '')):
            pos = str(context.get('position') or '')
            pos = pos[:1].upper() + pos[1:]
            end_part = f" {context['end_date']} kuniga qadar" if context.get('end_date') else ""
            text = (f" – {pos} O‘zbekiston Respublikasi Mehnat kodeksining 241-moddasiga asosan "
                    f"{context['start_date']} kunidan{end_part} ish haqi saqlanmagan holda ta’til berilsin.")
        else:
            year = f" {context['leave_work_year']} bo’lgan ish yili uchun" if context.get('leave_work_year') else ""
            end_part = f" {context['end_date']} kunigacha" if context.get('end_date') else ""
            days = f" {context['leave_days']} kalendar kunidan iborat" if context.get('leave_days') else ""
            text = (f" – {position}{year} {context['start_date']} kunidan{end_part}{days} har yilgi mehnat ta’tili berilsin."
                    f"\nHisobxona tomonidan belgilangan tartibda to’lovlar amalga oshirilsin.")
        if context.get('return_date'):
            text = text.replace("berilsin.", f"berilsin.\nXodimning ishga chiqish vaqti {context['return_date']} kuni deb belgilansin.", 1)
        return text

    if order_type == 'TRIP':
        end_part = f" {context['end_date']}gacha" if context.get('end_date') else ""
        what = f" Maqsad: {context['content']}." if context.get('content') else ""
        return f" {context['start_date']}dan{end_part} xizmat safariga yuborilsin.{what}"

    if order_type == 'BONUS':
        what = f" {context['content']}." if context.get('content') else ""
        return f" mehnatdagi yutuqlari uchun rag‘batlantirilsin.{what}"

    if order_type == 'DISCIPLINARY':
        what = f" {context['content']}." if context.get('content') else ""
        return f" mehnat intizomini buzganligi uchun intizomiy jazo qo‘llansin.{what}"

    if order_type == 'OTHER':
        return f" – {context.get('content') or context.get('basis') or ''}"

    if order_type == 'TRANSFER':
        return (
            f" {context['order_date']}dan {context['department']} bo'limidagi "
            f"{context['position']} lavozimiga o'tkazilsin."
        )

    if order_type == 'SALARY_CHANGE':
        return (
            f"ning oylik maoshi {context['order_date']}dan {context['new_salary_display']} "
            f"miqdorida belgilansin."
        )

    # HIRE
    return (
        f" – {context['order_date']}dan {context['rate']} hajmda shtatlar jadvalida "
        f"belgilangan oylik maosh bilan  {context['position']} lavozimiga ishga qabul qilinsin."
    )


_ORDER_FONT = 'Times New Roman'


def _style_run(run, size, bold=False, underline=False):
    """Run shriftini (lotin ham, kirill ham) bir xil Times New Roman qilib, o'lcham va ko'rinishini belgilaydi."""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    run.font.size = Pt(size)
    run.bold = bold
    run.underline = underline
    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts')
        rpr.insert(0, rfonts)
    for attr in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'):
        rfonts.set(qn(attr), _ORDER_FONT)
    return run


def _org_header_lines(org_name):
    """Tashkilot nomini qog'ozdagi ko'rinishga keltiradi: "ООО «NAMUNA" / "KORXONA»"."""
    m = re.match(r'^\s*["“«]\s*(.+?)\s*["”»]\s*(?:МЧЖ|MChJ|MCHJ|ООО)?\s*$', org_name or '')
    if not m:      # kutilmagan shakldagi nom — sozlamalardagidek, o'zgartirmasdan chiqariladi
        return [org_name or "ООО «NAMUNA KORXONA»"]
    words = m.group(1).split()
    half = (len(words) + 1) // 2
    return ["ООО «" + ' '.join(words[:half]), ' '.join(words[half:]) + "»" if words[half:] else "»"]


_SUBJECTS = {
    'HIRE': "Ishga qabul qilish to‘g‘risida",
    'DISMISSAL': "Mehnat shartnomasini bekor qilish to‘g‘risida",
    'LEAVE': "Har yilgi mehnat ta’tilini berish to‘g‘risida",
    'LEAVE_UNPAID': "Ish haqi saqlanmagan holda ta’til berish to‘g‘risida",
    'TRANSFER': "Boshqa lavozimga o‘tkazish to‘g‘risida",
    'SALARY_CHANGE': "Ish haqini o‘zgartirish to‘g‘risida",
    'TRIP': "Xizmat safariga yuborish to‘g‘risida",
    'BONUS': "Rag‘batlantirish to‘g‘risida",
    'DISCIPLINARY': "Intizomiy jazo qo‘llash to‘g‘risida",
}


def _order_subject(order_type_display, order_type=None, leave_type=None):
    key = 'LEAVE_UNPAID' if order_type == 'LEAVE' and leave_type == 'UNPAID' else order_type
    if key in _SUBJECTS:
        return _SUBJECTS[key]
    txt = order_type_display or ''
    return txt if txt.lower().endswith("to'g'risida") or txt.lower().endswith("to‘g‘risida") else f"{txt} to‘g‘risida"


def _new_order_document():
    doc = docx.Document()
    for section in doc.sections:
        section.page_width, section.page_height = Cm(21.0), Cm(29.7)
        section.left_margin, section.right_margin = Cm(2.0), Cm(1.5)
        section.top_margin, section.bottom_margin = Cm(1.5), Cm(1.5)
    return doc


def _append_order(doc, shared, items, new_page=False):
    """Hujjatga bitta buyruqni (bir yoki bir nechta xodim bandi bilan) qog'ozdagi shaklda qo'shadi.
    `new_page=True` — buyruq yangi sahifadan boshlanadi (oylik umumiy faylda har bir buyruq alohida sahifada).
    Shriftlar: tashkilot nomi 19 (qalin, tagiga chizilgan), sana 14, BUYRUQ № 16 (qalin), mavzu 12 (qalin),
    band matni 11 (tekis), imzolar ro'yxati 10. Hammasi Times New Roman.

    `items` — har bir xodim uchun: fio (BOSH HARFLARDA), body (F.I.O dan keyingi matn, '\\n' — yangi band),
    lines (qo'shimcha chiziqlar: ["Ro’yxat nomeri № 5.", "ASOS: ..."]), short (F.I.Sh. qisqa), last_name."""
    text_width = Cm(21.0 - 2.0 - 1.5)

    # 1. Tashkilot nomi — ikki qatorda, markazda
    for i, line in enumerate(_org_header_lines(shared.get('org_name'))):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        if new_page and i == 0:
            p.paragraph_format.page_break_before = True
        _style_run(p.add_run(line), 19, bold=True, underline=True)

    # 2. Sana (chapda) va shahar (o'ngda) — bir qatorda
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
    _style_run(p.add_run(f"{shared.get('order_date', '')}\tToshkent sh."), 14)

    # 3. BUYRUQ № N
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(10)
    _style_run(p.add_run(f"BUYRUQ № {shared.get('order_number', '')}"), 16, bold=True)

    # 4. Mavzu
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(10)
    _style_run(p.add_run(_order_subject(shared.get('order_type_display'), shared.get('order_type'), shared.get('leave_type'))), 12, bold=True)

    # 5. Bandlar — "1." raqami chapda, matn va keyingi qatorlar (Hisobxona, ASOS) raqamdan keyingi chiziqda tekislanadi
    indent = Cm(1.0)
    for idx, item in enumerate(items, start=1):
        body_lines = (item.get('body') or '').split('\n')
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pf = p.paragraph_format
        pf.left_indent, pf.first_line_indent, pf.space_after = indent, -indent, Pt(2)
        pf.tab_stops.add_tab_stop(indent, WD_TAB_ALIGNMENT.LEFT)
        _style_run(p.add_run(f"{idx}.\t"), 11, bold=True)
        _style_run(p.add_run(item['fio']), 11, bold=True)
        _style_run(p.add_run(body_lines[0]), 11)
        for extra in body_lines[1:] + list(item.get('lines', [])):
            q = doc.add_paragraph()
            q.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            q.paragraph_format.left_indent = indent
            q.paragraph_format.space_after = Pt(2)
            _style_run(q.add_run(extra.strip()), 11)
        doc.paragraphs[-1].paragraph_format.space_after = Pt(10)

    # 6. Direktor
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(24)
    p.paragraph_format.left_indent = Cm(2.5)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(11.0), WD_TAB_ALIGNMENT.LEFT)
    _style_run(p.add_run("Direktor"), 12, bold=True, underline=True)
    _style_run(p.add_run(f"\t{shared.get('leader_short_name') or shared.get('leader_name') or (str(shared.get('leader_surname', '')) + ' ' + str(shared.get('leader_initials', ''))).strip()}"), 12, bold=True)

    # 7. Tanishdim ro'yxati
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(26)
    p.paragraph_format.space_after = Pt(6)
    _style_run(p.add_run("Buyruq bilan tanishdim:"), 11)
    for item in items:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.left_indent = Cm(0.5)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(7.0), WD_TAB_ALIGNMENT.LEFT)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(12.5), WD_TAB_ALIGNMENT.LEFT)
        _style_run(p.add_run(item['short']), 10)
        _style_run(p.add_run("\t__________\t"), 10)
        _style_run(p.add_run("sana"), 10, underline=True)
        _style_run(p.add_run(" _____________"), 10)


def _render_standard_order(shared, items):
    """Bitta buyruq (bir yoki bir nechta xodim bilan) uchun alohida hujjat."""
    doc = _new_order_document()
    _add_logo_if_exists(doc)
    _append_order(doc, shared, items)
    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    return output.getvalue()


def _standard_item(context):
    """Bitta xodimning buyruqdagi bandi (F.I.O, matn, ASOS qatorlari, imzo qatori)."""
    is_hire = context.get('order_type', 'HIRE') == 'HIRE'
    lines = []
    if is_hire:
        lines.append(f"Ro’yxat nomeri № {context.get('registry_number') or context.get('tabel_number', '')}.")
    basis = context.get('basis') or ''
    if is_hire:
        who = f"{context['employee_initial_surname']}ning arizasi" if context.get('employee_initial_surname') else basis
        if basis and basis not in ("Xodim arizasi, mehnat shartnomasi", "Xodimning arizasi va mehnat shartnomasi"):
            who = basis
        lines.append(f"ASOS: {who} va {context.get('contract_date', '')}dagi {context.get('contract_number', '')}-son mehnat shartnomasi.")
    elif context.get('order_type') == 'DISMISSAL':
        lines.append(f"ASOS: O‘zbekiston Respublikasi Mehnat kodeksining {context.get('dismissal_articles', '160-, 172-moddalari')}"
                     f"{context.get('dismissal_asos_tail', '')}.")
    elif context.get('order_type') == 'LEAVE' and context.get('leave_type') == 'UNPAID':
        lines.append(f"ASOS: O‘zbekiston Respublikasi Mehnat kodeksining 241-moddasi, {context.get('employee_initial_surname', '')}ning arizasi.")
    elif context.get('order_type') == 'LEAVE':
        lines.append(f"ASOS: O’zbekiston Respublikasi Mehnat kodeksining 217-moddasi va {context.get('employee_initial_surname', '')}ning arizasi.")
    elif basis:
        lines.append(f"ASOS: {basis}")
    return {
        'fio': context['employee_full_name_upper'],
        'body': _build_order_body_text(context),
        'lines': lines,
        'short': context.get('employee_short_name', ''),
        'last_name': context.get('employee_last_name', ''),
    }


def create_standard_order_docx(context):
    """Bitta xodimga tegishli buyruq uchun standart blanka (qog'ozdagi buyruqlar shaklida)."""
    return _render_standard_order(context, [_standard_item(context)])


def create_standard_group_order_docx(shared, items):
    """Bitta buyruq raqami ostida bir nechta xodimni birlashtirgan (1, 2, 3-band) standart blanka."""
    rendered = []
    for item in items:
        basis_text = f"{item.get('employee_initial_surname') or item['employee_short_name']}ning arizasi"
        if item.get('basis') and item['basis'] not in ("Xodim arizasi, mehnat shartnomasi", "Xodimning arizasi va mehnat shartnomasi"):
            basis_text = item['basis']
        rendered.append({
            'fio': item['employee_full_name_upper'],
            'body': (f" – {shared['order_date']}dan {item['rate']} hajmda shtatlar jadvalida belgilangan oylik maosh bilan "
                     f"{str(item['position']).lower()} lavozimiga ishga qabul qilinsin."),
            'lines': [f"Ro’yxat nomeri № {item.get('registry_number') or item.get('tabel_number', '')}.",
                      f"ASOS: {basis_text} va {item.get('contract_date') or shared['order_date']}dagi {item['contract_number']}-son mehnat shartnomasi."],
            'short': item['employee_short_name'],
            'last_name': item['employee_last_name'],
        })
    return _render_standard_order(shared, rendered)


def create_standard_contract_docx(context):
    """
    Standart rasmiy Mehnat Shartnomasi blankasi (2 va 3-rasmlar bilan 1:1 bir xil).
    Standart korxona shakli.
    """
    doc = docx.Document()
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(1.0)
        s.right_margin = Inches(0.8)

    _add_logo_if_exists(doc)

    # Sarlavha
    p_num = doc.add_paragraph()
    p_num.paragraph_format.space_after = Pt(4)
    r_num = p_num.add_run(f"                          {context['contract_number']}-сон МЕХНАТ ШАРТНОМАСИ (КОНТРАКТ)")
    r_num.bold = True
    r_num.font.size = Pt(12)
    r_num.font.name = 'Times New Roman'

    # Sana va Joy (Jadval orqali chap va o'ngga)
    tbl_meta = doc.add_table(rows=1, cols=2)
    tbl_meta.columns[0].width = Inches(3.3)
    tbl_meta.columns[1].width = Inches(3.3)

    p_city = tbl_meta.cell(0, 0).paragraphs[0]
    r_c = p_city.add_run(context.get('city') or "Тошкент шаҳри")
    r_c.font.size = Pt(11)
    r_c.font.name = 'Times New Roman'

    p_dt = tbl_meta.cell(0, 1).paragraphs[0]
    p_dt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_d = p_dt.add_run(f"{context['contract_date']} йил" if not str(context['contract_date']).endswith("йил") else str(context['contract_date']))
    r_d.font.size = Pt(11)
    r_d.font.name = 'Times New Roman'

    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_after = Pt(4)

    # 1-band
    p1 = doc.add_paragraph()
    p1.paragraph_format.line_spacing = 1.15
    p1.paragraph_format.space_after = Pt(4)
    p1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r1_start = p1.add_run(
        f"1. Корхона (мулкчиликнинг барча шаклларидаги ташкилот, муассаса, шу жумладан, уларнинг алохида расмий бўлимлари) "
        f"{context['org_name']} Директори "
    )
    r1_start.font.size = Pt(10)
    r1_start.font.name = 'Times New Roman'

    r1_leader = p1.add_run(f"{context.get('leader_full_name', 'A’ZAMOV BOXODIR ABDUSALOMOVICH')} ")
    r1_leader.bold = True
    r1_leader.font.size = Pt(10)
    r1_leader.font.name = 'Times New Roman'

    r1_mid = p1.add_run("номидан, кейинги ўринларда “Иш берувчи” деб аталади ва фуқаро ")
    r1_mid.font.size = Pt(10)
    r1_mid.font.name = 'Times New Roman'

    r1_emp = p1.add_run(f"{context.get('employee_full_name_upper', context['employee_full_name'])} ")
    r1_emp.bold = True
    r1_emp.font.size = Pt(10)
    r1_emp.font.name = 'Times New Roman'

    r1_end = p1.add_run("(кейинги ўринларда “Ходим” деб юритилади) мазкур шартномани куйдагилар хакида туздик:")
    r1_end.font.size = Pt(10)
    r1_end.font.name = 'Times New Roman'

    # 2-band
    p2 = doc.add_paragraph()
    p2.paragraph_format.line_spacing = 1.15
    p2.paragraph_format.space_after = Pt(4)
    p2.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r2_start = p2.add_run("2. Ходим ")
    r2_start.font.size = Pt(10)
    r2_start.font.name = 'Times New Roman'

    r2_emp = p2.add_run(f"{context.get('employee_full_name_upper', context['employee_full_name'])} ")
    r2_emp.bold = True
    r2_emp.font.size = Pt(10)
    r2_emp.font.name = 'Times New Roman'

    r2_mid = p2.add_run(f"{context['org_name']} га  ")
    r2_mid.font.size = Pt(10)
    r2_mid.font.name = 'Times New Roman'

    r2_pos = p2.add_run(f"{context['position']} ")
    r2_pos.font.size = Pt(10)
    r2_pos.font.name = 'Times New Roman'

    r2_end = p2.add_run(f"лавозимига {context.get('rate_text', '')}ишга кабул  қилинади.")
    r2_end.font.size = Pt(10)
    r2_end.font.name = 'Times New Roman'

    # 3, 4, 5, 6-bandlar (Indent bilan)
    lines_indented = [
        ("3. Шартнома асосий иш бўйича ҳисобланади.", False, ""),
        (f"4. Шартнома муддати {context['contract_type_display']}.", False, ""),
        ("5. Шартнома бўйича иш бошланиши: ", True, f"{context['start_date']} йил"),
        (f"6. Синов муддати: {context['probation_months']}ой." if context['probation_months'] else "6. Синов муддати: синов муддатисиз.", False, ""),
    ]

    for line_text, has_bold, bold_part in lines_indented:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Inches(0.4)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(line_text)
        r.font.size = Pt(10)
        r.font.name = 'Times New Roman'
        if has_bold:
            rb = p.add_run(bold_part)
            rb.bold = True
            rb.font.size = Pt(10)
            rb.font.name = 'Times New Roman'

    # 7-band: Ходимнинг мажбуриятлари
    p7_head = doc.add_paragraph()
    p7_head.paragraph_format.first_line_indent = Inches(0.4)
    p7_head.paragraph_format.space_after = Pt(2)
    r7_h = p7_head.add_run("7. Ходимнинг мажбуриятлари:")
    r7_h.bold = True
    r7_h.font.size = Pt(10)
    r7_h.font.name = 'Times New Roman'

    emp_duties = [
        "а) меҳнат ва технология интизоми (ички меҳнат тартиби қоидалари, уставлар ва интизом тўғрисидаги қоидалар) га риоя қилиш;",
        "б) иш берувчининг қонуний фармойишларини бажариш;",
        "в) меҳнатни муҳофаза қилиш, хавфсизлик техникаси ва ишлаб чиқариш санитарияси талабларига риоя қилиш;",
        "г) лавозим йўриқномаларига риоя қилиш;",
        "д) ЯТММ, ММ билан назарда тутилган малака мажбуриятларига риоя қилиш;",
        "е) қонун ҳужжатлари ва бошқа норматив ҳужжатларга риоя қилиш;",
        "ж) жамоа шартномаси шартларига риоя қилиш;",
        "з) ходим томонидан қабул қилинадиган бошқа мажбуриятлар.",
    ]
    for d in emp_duties:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Inches(0.2)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(d)
        r.font.size = Pt(9.5)
        r.font.name = 'Times New Roman'

    # Ajratuvchi chiziq
    p_sep = doc.add_paragraph()
    p_sep.paragraph_format.space_before = Pt(4)
    p_sep.paragraph_format.space_after = Pt(4)
    r_sep = p_sep.add_run("_________________________________________________________________________________")
    r_sep.font.size = Pt(8)
    r_sep.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    # 8-band: Иш берувчининг мажбуриятлари
    p8_head = doc.add_paragraph()
    p8_head.paragraph_format.first_line_indent = Inches(0.4)
    p8_head.paragraph_format.space_after = Pt(2)
    r8_h = p8_head.add_run("8. Иш берувчининг мажбуриятлари:")
    r8_h.bold = True
    r8_h.font.size = Pt(10)
    r8_h.font.name = 'Times New Roman'

    employer_duties = [
        "а) ходимнинг меҳнатини ташкил этиш, ходимни Меҳнатни муҳофаза қилиш ва хавфсизлик техникаси қоидалари, лавозим йўриқномалари, жамоа шартномаси ва бошқа норматив ва маҳаллий ҳужжатлар билан таништириш;",
        "б) меҳнат ва ишлаб чиқариш интизомини таъминлаш;",
        "в) иш ҳақини ўз вақтида тўлаш;",
        "г) хавфсиз ва самарали меҳнат учун шарт-шароитлар яратиш, ходимни ўқитиш, унга меҳнатнинг хавфсиз шарт-шароити тўғрисида йўл-йўриқ бериш;",
        "д) иш жойини меҳнатни муҳофаза қилиш ва хавфсизлик техникаси қоидаларига мувофиқ жиҳозлаш;",
        "ж) қонун ҳужжатларига ва бошқа норматив ҳужжатларга риоя қилиш;",
        "з) жамоа шартномаси шартларига риоя қилиш;",
        "и) иш берувчи томонидан қабул қилинадиган бошқа мажбуриятлар:",
    ]
    for ed in employer_duties:
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Inches(0.2)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(ed)
        r.font.size = Pt(9.5)
        r.font.name = 'Times New Roman'

    # Ajratuvchi chiziq
    p_sep2 = doc.add_paragraph()
    p_sep2.paragraph_format.space_before = Pt(4)
    p_sep2.paragraph_format.space_after = Pt(4)
    r_sep2 = p_sep2.add_run("_________________________________________________________________________________")
    r_sep2.font.size = Pt(8)
    r_sep2.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    # 9-band: Иш куни режими
    p9 = doc.add_paragraph()
    p9.paragraph_format.first_line_indent = Inches(0.4)
    p9.paragraph_format.space_after = Pt(4)
    r9 = p9.add_run(f"9.  Иш куни режими {context['working_hours']}.")
    r9.font.size = Pt(10)
    r9.font.name = 'Times New Roman'

    # 10-band: Меҳнатга ҳақ тўлаш
    p10_head = doc.add_paragraph()
    p10_head.paragraph_format.first_line_indent = Inches(0.4)
    p10_head.paragraph_format.space_after = Pt(2)
    r10_h = p10_head.add_run("10. Меҳнатга хак тўлаш.\nХодимга қуйидагича ҳақ тўлаш белгиланади:")
    r10_h.bold = True
    r10_h.font.size = Pt(10)
    r10_h.font.name = 'Times New Roman'

    p10_a = doc.add_paragraph()
    p10_a.paragraph_format.first_line_indent = Inches(0.2)
    p10_a.paragraph_format.space_after = Pt(2)
    p10_a.add_run("а)   штат жадвалидаги лавозим иш хақи;").font.name = 'Times New Roman'

    p10_b = doc.add_paragraph()
    p10_b.paragraph_format.first_line_indent = Inches(0.2)
    p10_b.paragraph_format.space_after = Pt(2)
    p10_b.add_run("б) амалдаги қонун ва норматив хужжатларга мувофиқ меҳнат шароитлари билан боғлик бўлган кўшимча хақ, устама, компенсациялар;").font.name = 'Times New Roman'

    p10_c = doc.add_paragraph()
    p10_c.paragraph_format.first_line_indent = Inches(0.2)
    p10_c.paragraph_format.space_after = Pt(4)
    p10_c.add_run("в) жамоа шартномаси шартлари билан назарда тутилган, шунингдек, берилган (мавжуд) ҳуқуқлар ва маблағлар доирасида раҳбар томонидан белгиланадиган қўшимча ҳақ, устама, мукофот, тақдирлашлар ва рағбатлантирувчи турдаги бошқа тўловлар;").font.name = 'Times New Roman'

    # 11-band: Ходимга таътил
    p11 = doc.add_paragraph()
    p11.paragraph_format.first_line_indent = Inches(0.4)
    p11.paragraph_format.space_after = Pt(2)
    r11 = p11.add_run("11. Ходимга:")
    r11.bold = True
    r11.font.size = Pt(10)
    r11.font.name = 'Times New Roman'

    p11_a = doc.add_paragraph()
    p11_a.paragraph_format.first_line_indent = Inches(0.2)
    p11_a.paragraph_format.space_after = Pt(4)
    p11_a.add_run(f"а)  асосий таътил (мехнат таътили) {context['vacation_days']} календарь кунидан иборат.").font.name = 'Times New Roman'

    # 12-band
    p12 = doc.add_paragraph()
    p12.paragraph_format.first_line_indent = Inches(0.4)
    p12.paragraph_format.space_after = Pt(14)
    p12.add_run("12. Мехнат шартномаси (контракт) нинг мехнат шароитлари ва унга хак тўлаш хусусиятлари, ижтимоий химоя, имтиёзлар, кафолатлар ва хокозолар билан боғлик бўлган бошка шартлар.").font.name = 'Times New Roman'

    # Tomonlarning manzillari va imzolari
    p_rek = doc.add_paragraph()
    p_rek.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_rek.paragraph_format.space_after = Pt(10)
    r_rek = p_rek.add_run("Томонларнинг манзиллари ва имзолари:")
    r_rek.bold = True
    r_rek.font.size = Pt(11)
    r_rek.font.name = 'Times New Roman'

    # Imzolar jadvali (3-rasmdagidek)
    t_rek = doc.add_table(rows=1, cols=2)
    t_rek.alignment = WD_TABLE_ALIGNMENT.CENTER
    t_rek.columns[0].width = Inches(3.3)
    t_rek.columns[1].width = Inches(3.3)

    # Chap ustun: Xodim
    cell_l = t_rek.cell(0, 0)
    p_l = cell_l.paragraphs[0]
    p_l.paragraph_format.line_spacing = 1.15
    r_h_lbl = p_l.add_run("Ходим:\n")
    r_h_lbl.bold = True
    r_h_lbl.font.name = 'Times New Roman'

    r_h_fio = p_l.add_run(f"{context.get('employee_full_name_upper', context['employee_full_name'])}\n")
    r_h_fio.bold = True
    r_h_fio.font.name = 'Times New Roman'

    r_h_info = p_l.add_run(
        f"Манзили  : {context.get('address', '—')}\n"
        f"Паспорт: {context.get('passport', '—')}\n"
        f"ПИНФЛ: {context.get('pinfl', '—')}\n\n\n"
        f"   __________________\n"
        f"        (имзо)\n"
        f"“_____”__________202__ йил"
    )
    r_h_info.font.name = 'Times New Roman'

    # O'ng ustun: Ish beruvchi
    cell_r = t_rek.cell(0, 1)
    p_r = cell_r.paragraphs[0]
    p_r.paragraph_format.line_spacing = 1.15
    r_b_lbl = p_r.add_run("Иш берувчи:\n")
    r_b_lbl.bold = True
    r_b_lbl.font.name = 'Times New Roman'

    r_b_org = p_r.add_run(f"{context['org_name']}\n")
    r_b_org.bold = True
    r_b_org.font.name = 'Times New Roman'

    r_b_dir = p_r.add_run(f"{context.get('leader_full_name', 'A’ZAMOV BOXODIR ABDUSALOMOVICH')}\n")
    r_b_dir.bold = True
    r_b_dir.font.name = 'Times New Roman'

    r_b_info = p_r.add_run(
        f"Манзили: {context.get('org_address', 'Тошкент шаҳар, Янги ҳаёт тумани, Чарогон МФЙ, Дўстлик 2 даҳаси, 35-А-уй')}\n\n\n"
        f"   __________________\n"
        f"        (имзо)\n"
        f"“_____”__________202__ йил"
    )
    r_b_info.font.name = 'Times New Roman'

    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    return output.getvalue()


def create_standard_job_description_docx(context):
    """Standart rasmiy Lavozim Yo'riqnomasi blankasi (.docx)."""
    doc = docx.Document()
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(1.0)
        s.right_margin = Inches(0.8)

    _add_logo_if_exists(doc)

    # Tasdiqlash ustuni (o'ng tomonda)
    tbl_appr = doc.add_table(rows=1, cols=2)
    tbl_appr.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_appr.columns[0].width = Inches(3.3)
    tbl_appr.columns[1].width = Inches(3.3)
    
    p_appr = tbl_appr.cell(0, 1).paragraphs[0]
    p_appr.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r_appr = p_appr.add_run(
        f"TASDIQLAYMAN\n{context['org_name']}\n{context['org_leader_title']}\n"
        f"_________________ (Imzo)\n\"___\" _________ 202__ y."
    )
    r_appr.font.size = Pt(11)
    r_appr.font.name = 'Times New Roman'

    doc.add_paragraph()

    # Sarlavha
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"LAVOZIM YO'RIQNOMASI\n{context['position'].upper()}\n")
    r.bold = True
    r.font.size = Pt(14)
    r.font.name = 'Times New Roman'

    sections_text = [
        ("1. UMUMIY QOIDALAR",
         f"1.1. Mazkur lavozim yo'riqnomasi {context['department']} bo'limining {context['position']} lavozimidagi xodimning huquq va majburiyatlarini belgilaydi.\n"
         f"1.2. Xodim o'z faoliyatida O'zbekiston Respublikasi qonunlari, korxona ustavi va ichki mehnat tartibi qoidalariga amal qiladi.\n"
         f"1.3. Xodim bevosita bo'lim rahbariga bo'ysunadi."),
        ("2. MALAKA TALABLARI",
         "2.1. Tegishli mutaxassislik bo'yicha oliy yoki o'rta-maxsus ma'lumot.\n"
         "2.2. O'z sohasi bo'yicha kamida 1 yillik ish tajribasi va kompyuter savodxonligi."),
        ("3. LAVOZIM MAJBURIYATLARI",
         "3.1. O'z xizmat vazifalarini o'z vaqtida va sifatli bajarish.\n"
         "3.2. Mehnat intizomiga, texnika xavfsizligi va mehnatni muhofaza qilish qoidalariga rioya qilish.\n"
         "3.3. Rahbariyat tomonidan berilgan qonuniy topshiriqlarni bajarish."),
        ("4. HUQUQLAR VA JAVOBGARLIK",
         "4.1. Xodim o'z vazifalarini bajarish uchun zarur bo'lgan axborot va hujjatlarni talab qilish huquqiga ega.\n"
         "4.2. Xodim o'z xizmat vazifalarini lozim darajada bajarmaganligi yoki qonunbuzilishlar uchun amaldagi qonunchilikka muvofiq javobgardir."),
    ]

    for title, body in sections_text:
        doc.add_paragraph()
        p_sec = doc.add_paragraph()
        r_sec = p_sec.add_run(title)
        r_sec.bold = True
        r_sec.font.size = Pt(11)
        r_sec.font.name = 'Times New Roman'

        p_b = doc.add_paragraph()
        p_b.paragraph_format.first_line_indent = Inches(0.5)
        p_b.paragraph_format.line_spacing = 1.15
        p_b.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        r_b = p_b.add_run(body)
        r_b.font.size = Pt(11)
        r_b.font.name = 'Times New Roman'

    # Tanishdim imzosi
    doc.add_paragraph()
    doc.add_paragraph()
    p_ack = doc.add_paragraph()
    r_ack = p_ack.add_run(
        f"Lavozim yo'riqnomasi bilan tanishdim va nusxasini oldim:\n"
        f"Xodim: _________________ ({context['employee_short_name']})      Sana: \"___\" _________ 202__ y."
    )
    r_ack.font.size = Pt(11)
    r_ack.font.name = 'Times New Roman'

    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    return output.getvalue()


# =============================================================================
#  ASOSIY GENERATSIYA FUNKSIYALARI
# =============================================================================

def generate_order_docx(order):
    """
    Buyruq uchun .docx faylni shakllantiradi va order.generated_docx ga saqlaydi.
    1. Agar DocumentTemplate mavjud bo'lsa -> Hybrid Renderer orqali to'ldiradi.
    2. Aks holda -> create_standard_order_docx bilan yaratadi.
    """
    context = get_order_context(order)
    type_map = {
        'HIRE': 'HIRE_ORDER',
        'DISMISSAL': 'DISMISSAL_ORDER',
        'TRANSFER': 'TRANSFER_ORDER',
        'LEAVE': 'LEAVE_ORDER',
        'TRIP': 'TRIP_ORDER',
        'BONUS': 'BONUS_ORDER',
        'DISCIPLINARY': 'DISCIPLINARY_ORDER',
        'SALARY_CHANGE': 'SALARY_ORDER',
    }
    tmpl_type = type_map.get(order.order_type, 'OTHER')

    tmpl = DocumentTemplate.objects.filter(template_type=tmpl_type, is_active=True, is_deleted=False).first()
    # "Har yilgi ta'til" shabloni faqat ish haqi saqlangan ta'til uchun; saqlanmagan ta'til standart blankadan chiqadi
    if tmpl and order.order_type == 'LEAVE' and (order.extra_data or {}).get('leave_type') == 'UNPAID':
        tmpl = None

    file_bytes = None
    if tmpl and tmpl.file and os.path.exists(tmpl.file.path):
        file_bytes = render_docx_hybrid(tmpl.file.path, context)

    if not file_bytes:
        file_bytes = create_standard_order_docx(context)

    file_bytes = localize_docx(file_bytes)      # sozlamadagi yozuvga (lotin/kirill) keltirish
    filename = f"Buyruq_{order.order_number or order.pk}_{order.order_type}.docx"
    order.generated_docx.save(filename, ContentFile(file_bytes), save=False)
    order.save(update_fields=['generated_docx'])
    return order.generated_docx.url


def _group_shared(first_context):
    return {
        'org_name': first_context['org_name'],
        'order_date': first_context['order_date'],
        'order_number': first_context['order_number'],
        'order_type_display': first_context['order_type_display'],
        'order_type': first_context.get('order_type'),
        'leave_type': first_context.get('leave_type'),
        'leader_surname': first_context['leader_surname'],
        'leader_initials': first_context['leader_initials'],
        'leader_name': first_context['leader_name'],
    }


def generate_group_order_docx(orders):
    """Bitta buyruq raqami ostida bir nechta xodimni birlashtirgan (guruh holda qabul, bo'shatish, ta'til)
    Order'lar ro'yxati uchun BITTA birlashtirilgan .docx yaratadi va uni har bir Order'ning generated_docx
    maydoniga saqlaydi. Faqat standart (ichki) blankadan foydalanadi — yuklangan shablonlar bitta xodimga mo'ljallangan."""
    if not orders:
        return None

    contexts = [get_order_context(o) for o in orders]
    shared = _group_shared(contexts[0])
    file_bytes = localize_docx(_render_standard_order(shared, [_standard_item(c) for c in contexts]))

    filename = f"Buyruq_{shared['order_number']}_guruh.docx"
    for order in orders:
        order.generated_docx.save(filename, ContentFile(file_bytes), save=False)
        order.save(update_fields=['generated_docx'])
    return file_bytes


def build_monthly_orders_docx(year, month):
    """Oy davomida chiqarilgan barcha (tasdiqlangan) buyruqlarni BITTA Word faylga jamlaydi: har bir buyruq
    (bir raqamli bir nechta xodim — bitta buyruq) yangi sahifadan, buyruq raqami tartibida. Bo'sh bo'lsa None."""
    orders = list(Order.objects.filter(order_date__year=year, order_date__month=month, status=Order.Status.APPROVED)
                  .exclude(order_number='').select_related('employee').order_by('order_date', 'id'))
    if not orders:
        return None

    def number_key(o):
        m = re.match(r'\d+', o.order_number or '')
        return int(m.group(0)) if m else 10 ** 6

    groups = {}
    for o in orders:
        groups.setdefault((o.order_date, o.order_number, o.order_type), []).append(o)
    ordered = sorted(groups.items(), key=lambda kv: (kv[0][0], number_key(kv[1][0]), kv[0][1], kv[0][2]))

    doc = _new_order_document()
    _add_logo_if_exists(doc)
    for index, (_key, members) in enumerate(ordered):
        contexts = [get_order_context(o) for o in members]
        _append_order(doc, _group_shared(contexts[0]), [_standard_item(c) for c in contexts], new_page=index > 0)
    out = io.BytesIO()
    doc.save(out)
    return localize_docx(out.getvalue())


def sync_leave_statuses(today=None):
    """Xodimlarning "Ta'tilda" holatini tasdiqlangan ta'til buyruqlari sanalariga moslaydi:
    bugun ta'til oralig'ida bo'lganlar -> ON_LEAVE, ta'tili tugaganlar (yoki hali boshlanmaganlar) -> ACTIVE.
    Bo'shatilgan xodimlarga tegmaydi."""
    from django.db.models import Q
    from django.utils import timezone
    from apps.employees.models import Employee

    today = today or timezone.now().date()
    on_leave = set(
        Order.objects.filter(order_type='LEAVE', status='APPROVED', start_date__lte=today, employee__isnull=False)
        .filter(Q(end_date__gte=today) | Q(end_date__isnull=True)).values_list('employee_id', flat=True)
    )
    Employee.objects.filter(status='ACTIVE', pk__in=on_leave).update(status='ON_LEAVE')
    Employee.objects.filter(status='ON_LEAVE').exclude(pk__in=on_leave).update(status='ACTIVE')


def apply_order_effects(order):
    """Buyruq turiga qarab xodim/mehnat munosabati holatini kuchga kiritadi.
    `order_approve_view` (qo'lda tasdiqlash) va `order_issue_view` (darhol
    chiqarish) ikkalasi ham shu funksiyani ishlatadi — bir xil biznes
    qoidalari ikki joyda takrorlanmasligi uchun."""
    from apps.employees.models import Employment
    from apps.structure.models import StaffUnit

    emp = order.employee
    if not emp:
        return

    if order.order_type == Order.OrderType.DISMISSAL:
        emp.status = 'DISMISSED'
        emp.dismissal_date = order.end_date or order.order_date
        emp.save(update_fields=['status', 'dismissal_date'])
        emp.employments.filter(status='ACTIVE').update(status='TERMINATED', end_date=emp.dismissal_date)

    elif order.order_type == Order.OrderType.HIRE:
        emp.status = 'ACTIVE'
        emp.hire_date = order.start_date or order.order_date
        emp.save(update_fields=['status', 'hire_date'])

    elif order.order_type == Order.OrderType.LEAVE:
        sync_leave_statuses()   # ta'til boshlanish/tugash sanasiga qarab ON_LEAVE <-> ACTIVE

    elif order.order_type == Order.OrderType.TRANSFER:
        new_unit_id = (order.extra_data or {}).get('new_staff_unit_id')
        if new_unit_id:
            new_unit = StaffUnit.objects.select_related('department', 'position').get(pk=new_unit_id)
            old_employment = emp.current_employment
            effective_date = order.start_date or order.order_date
            if old_employment:
                old_employment.status = 'TERMINATED'
                old_employment.end_date = effective_date
                old_employment.save(update_fields=['status', 'end_date'])
            Employment.objects.create(
                employee=emp,
                department=new_unit.department,
                position=new_unit.position,
                staff_unit=new_unit,
                start_date=effective_date,
                salary=old_employment.salary if old_employment else new_unit.salary,
                rate=old_employment.rate if old_employment else 1,
                status='ACTIVE',
            )

    elif order.order_type == Order.OrderType.SALARY_CHANGE:
        new_salary = (order.extra_data or {}).get('new_salary')
        if new_salary:
            employment = emp.current_employment
            if employment:
                employment.salary = new_salary
                employment.save(update_fields=['salary'])


def generate_contract_docx(contract):
    """Mehnat shartnomasi uchun .docx faylni shakllantiradi."""
    emp = contract.employee
    employment = contract.employment

    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()

    context = {
        'org_name': cs.org_name,
        'org_leader_title': cs.org_leader_title,
        'leader_full_name': cs.leader_full_name,
        'leader_short_name': cs.leader_short_name,
        'deputy_leader_title': cs.deputy_leader_title,
        'deputy_leader_full_name': cs.deputy_leader_full_name,
        'deputy_leader_short_name': cs.deputy_leader_short_name,
        'org_address': cs.address,
        'city': cs.city,
        'contract_number': contract.contract_number,
        'contract_date': contract.contract_date.strftime('%d.%m.%Y') if contract.contract_date else "",
        'contract_type_display': "номуайян муддатга" if contract.contract_type == 'INDEFINITE' else f"муддатли ({contract.term_months or ''} ой)",
        'probation_months': contract.probation_months,
        'probation_text': f"{contract.probation_months}ой" if contract.probation_months else "синов муддатисиз",
        'start_date': employment.start_date.strftime('%d.%m.%Y') if employment and employment.start_date else "",
        'position': employment.position.title if employment else "",
        'department': employment.department.name if employment else "",
        'salary': format_currency_uz(contract.salary),
        'salary_words': amount_to_words_uz(contract.salary),
        'working_hours': contract.working_hours,
        'vacation_days': contract.vacation_days,
        # O'rindoshlik (to'liq bo'lmagan stavka) bo'lsa: "0,5 ставка ўриндошлик бўйича " (aks holda bo'sh)
        'rate_text': (f"{str(employment.rate).rstrip('0').rstrip('.').replace('.', ',')} ставка ўриндошлик бўйича "
                      if employment and (employment.rate < 1 or employment.contract_type == 'PART_TIME') else ""),
        'employee_full_name': emp.full_name,
        'employee_full_name_upper': emp.full_name.upper(),
        'employee_short_name': emp.short_name,
        'passport': emp.passport_series_number,
        'pinfl': emp.pinfl,
        'address': _blank_if_placeholder(emp.address_residential),
    }

    # Avval aynan shu lavozimga xos maxsus shartnoma shabloni bormi tekshiramiz
    tmpl = None
    if employment and employment.position:
        tmpl = DocumentTemplate.objects.filter(
            template_type='CONTRACT',
            position=employment.position,
            is_active=True,
            is_deleted=False
        ).first()

    if not tmpl:
        tmpl = DocumentTemplate.objects.filter(
            template_type='CONTRACT',
            position__isnull=True,
            is_active=True,
            is_deleted=False
        ).first()
    
    file_bytes = None
    if tmpl and tmpl.file and os.path.exists(tmpl.file.path):
        file_bytes = render_docx_hybrid(tmpl.file.path, context)

    if not file_bytes:
        file_bytes = create_standard_contract_docx(context)

    file_bytes = localize_docx(file_bytes)
    filename = f"Shartnoma_{contract.contract_number}_{emp.pk}.docx"
    contract.generated_docx.save(filename, ContentFile(file_bytes), save=False)
    contract.save(update_fields=['generated_docx'])
    return contract.generated_docx.url


_CYR2LAT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo', 'ж': 'j', 'з': 'z', 'и': 'i', 'й': 'y',
    'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f',
    'х': 'x', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sh', 'ъ': "'", 'ь': '', 'ы': 'i', 'э': 'e', 'ю': 'yu',
    'я': 'ya', 'ў': "o'", 'қ': 'q', 'ғ': "g'", 'ҳ': 'h',
}


def translit_uz(text):
    """Kirill (o'zbek) matnini lotinga o'giradi; lotin harflar o'zgarishsiz qoladi."""
    out = []
    for ch in text or '':
        low = ch.lower()
        if low in _CYR2LAT:
            lat = _CYR2LAT[low]
            out.append(lat.capitalize() if ch != low and lat else lat)
        else:
            out.append(ch)
    return ''.join(out)


def _title_stems(title):
    t = re.sub(r"[‘’ʻʼ`´']", '', translit_uz(title)).lower()
    return {w[:5] for w in re.findall(r'[a-z]{4,}', t)} - {'lavoz', 'xodim', 'mashi'}


def resolve_job_description_template(pos):
    """Lavozim uchun yo'riqnoma shablonini topadi. Qaytaradi: (shablon yoki None, o'zganikimi).
    Tartib: lavozimning o'z shabloni -> qo'lda tanlangan o'xshash lavozim shabloni
    -> nomi o'xshash (shu bo'limdagi) lavozim shabloni."""
    base = DocumentTemplate.objects.filter(template_type='JOB_DESCRIPTION', is_active=True, is_deleted=False)
    own = base.filter(position=pos).first()
    if own:
        return own, False
    chosen = pos.job_description_template
    if chosen and chosen.is_active and not chosen.is_deleted and chosen.template_type == 'JOB_DESCRIPTION':
        return chosen, chosen.position_id != pos.pk
    stems = _title_stems(pos.title)
    best, best_score = None, 0
    if stems:
        for cand in base.filter(position__department=pos.department).exclude(position=pos).select_related('position'):
            score = len(stems & _title_stems(cand.position.title))
            if score > best_score:
                best, best_score = cand, score
    return (best, True) if best else (None, False)


def _case_like(sample, text):
    if sample.isupper():
        return text.upper()
    if sample[:1].isupper():
        return text[:1].upper() + text[1:]
    return text.lower()


def _adapt_position_name(file_bytes, src_title, dst_title):
    """O'xshash lavozim shabloni olinganda hujjatdagi lavozim nomini (sarlavha va matn ichida)
    yangi lavozim nomiga almashtiradi. Mazmun (vazifalar) o'xshash lavozimniki bo'lib qoladi."""
    dst = translit_uz(dst_title).strip()
    src_words = re.findall(r"[A-Za-z'’]+", translit_uz(src_title))
    d = docx.Document(io.BytesIO(file_bytes))
    pat = None
    if src_words:
        pat = re.compile(r"[\s]+".join(re.escape(w).replace("'", "['’‘ʻ]") for w in src_words), re.IGNORECASE)

    def replace_span(p, i, j, new):
        pos, first = 0, True
        for r in p.runs:
            t = r.text
            s_, e_ = pos, pos + len(t)
            pos = e_
            if e_ <= i or s_ >= j:
                continue
            a, b = max(i, s_) - s_, min(j, e_) - s_
            if first:
                r.text = t[:a] + new + t[b:]
                first = False
            else:
                r.text = t[:a] + t[b:]

    for p in d.paragraphs:
        full = ''.join(r.text for r in p.runs)
        m = re.match(r"^(.*?)(\s*LAVOZIM\s+YO.RIQNOMASI.*)$", full, re.IGNORECASE)
        if m and m.group(1).strip() and m.group(1).isupper():
            replace_span(p, 0, len(m.group(1)), dst.upper())
            continue
        if pat:
            while True:
                full = ''.join(r.text for r in p.runs)
                mm = next((x for x in pat.finditer(full) if x.group(0).lower() != dst.lower()), None)
                if not mm:
                    break
                replace_span(p, mm.start(), mm.end(), _case_like(mm.group(0), dst))
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def generate_job_description_docx(job_desc):
    """Lavozim yo'riqnomasi uchun .docx faylni shakllantiradi."""
    pos = job_desc.position
    emp = job_desc.employee
    dept = job_desc.employment.department if job_desc.employment else pos.department

    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()

    context = {
        'org_name': cs.org_name,
        'org_leader_title': cs.org_leader_title,
        'leader_full_name': cs.leader_full_name,
        'leader_short_name': cs.leader_short_name,
        'deputy_leader_title': cs.deputy_leader_title,
        'deputy_leader_full_name': cs.deputy_leader_full_name,
        'deputy_leader_short_name': cs.deputy_leader_short_name,
        'position': pos.title,
        'department': dept.name if dept else "",
        'employee_full_name': emp.full_name,
        'employee_short_name': emp.short_name,
        'tabel_number': emp.tabel_number,
    }

    # 1) lavozimning o'z shabloni; 2) o'xshash lavozim shabloni (qo'lda tanlangan yoki nomi bo'yicha topilgan);
    # 3) umumiy lavozim yo'riqnomasi shabloni
    tmpl, borrowed = resolve_job_description_template(pos)
    if not tmpl:
        tmpl = DocumentTemplate.objects.filter(
            template_type='JOB_DESCRIPTION',
            position__isnull=True,
            is_active=True,
            is_deleted=False
        ).first()

    file_bytes = None
    if tmpl and tmpl.file and os.path.exists(tmpl.file.path):
        file_bytes = render_docx_hybrid(tmpl.file.path, context)
        if file_bytes and borrowed and tmpl.position:
            file_bytes = _adapt_position_name(file_bytes, tmpl.position.title, pos.title)

    if not file_bytes:
        file_bytes = create_standard_job_description_docx(context)

    file_bytes = localize_docx(file_bytes)
    filename = f"Yoriqnoma_{pos.pk}_{emp.pk}.docx"
    job_desc.generated_docx.save(filename, ContentFile(file_bytes), save=False)
    job_desc.save(update_fields=['generated_docx'])
    return job_desc.generated_docx.url


# =============================================================================
#  NAMUNAVIY SHABLON GENERATORLARI (yuklab olish uchun)
# =============================================================================

def generate_sample_template_docx(template_type):
    """Foydalanuvchi yuklab olishi uchun namunaviy .docx shablon yaratadi.
    Shablonda barcha {{ o'zgaruvchilar }} to'g'ri joylashtirilib,
    foydalanuvchi o'z dizayni bilan qayta yuklashi mumkin.
    
    Returns: (bytes, filename)
    """
    generators = {
        'HIRE_ORDER': _sample_hire_order,
        'DISMISSAL_ORDER': _sample_dismissal_order,
        'TRANSFER_ORDER': _sample_transfer_order,
        'LEAVE_ORDER': _sample_leave_order,
        'TRIP_ORDER': _sample_trip_order,
        'BONUS_ORDER': _sample_bonus_order,
        'DISCIPLINARY_ORDER': _sample_disciplinary_order,
        'SALARY_ORDER': _sample_salary_order,
        'CONTRACT': _sample_contract,
        'JOB_DESCRIPTION': _sample_job_description,
    }
    
    gen_func = generators.get(template_type)
    if not gen_func:
        return None, None
    
    return gen_func()


def _make_doc_with_margins():
    """Standart sahifa chegaralari bilan yangi hujjat yaratadi."""
    doc = docx.Document()
    for s in doc.sections:
        s.top_margin = Inches(0.8)
        s.bottom_margin = Inches(0.8)
        s.left_margin = Inches(1.0)
        s.right_margin = Inches(0.8)
    return doc


def _add_styled_para(doc, text, bold=False, italic=False, size=12, align=None, indent=False):
    """Formatlangan paragraf qo'shadi."""
    p = doc.add_paragraph()
    if align:
        p.alignment = align
    if indent:
        p.paragraph_format.first_line_indent = Inches(0.5)
    p.paragraph_format.line_spacing = 1.15
    r = p.add_run(text)
    r.bold = bold
    r.italic = italic
    r.font.size = Pt(size)
    r.font.name = 'Times New Roman'
    return p, r


def _add_info_box(doc):
    """Namunaviy shablonlar toza rasmiy ko'rinishda bo'lishi uchun ogohlantirishsiz qoldiramiz."""
    pass


def _doc_to_bytes(doc):
    """Hujjatni bytes ga aylantiradi."""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _sample_hire_order():
    """Ishga qabul buyrug'i namunaviy shabloni (2-rasm bilan 1:1 bir xil)."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)

    # 1. Tashkilot nomi (Markazda, Bold, Underline)
    p_org = doc.add_paragraph()
    p_org.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_org.paragraph_format.space_after = Pt(12)
    p_org.paragraph_format.line_spacing = 1.15
    r_org = p_org.add_run("OOO «NAMUNA KORXONA»")
    r_org.bold = True
    r_org.underline = True
    r_org.font.size = Pt(16)
    r_org.font.name = 'Times New Roman'

    # 2. Sana va Shahar
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("Toshkent sh.").font.name = 'Times New Roman'

    # Bo'sh masofa
    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_after = Pt(6)

    # 3. BUYRUQ sarlavhasi (Markazda, Bold)
    p_t = doc.add_paragraph()
    p_t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_t.paragraph_format.space_after = Pt(14)
    r_t = p_t.add_run("BUYRUQ № {{ order_number }}")
    r_t.bold = True
    r_t.font.size = Pt(16)
    r_t.font.name = 'Times New Roman'

    # 4. Mavzu (Chapda, Bold)
    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_sub.paragraph_format.space_after = Pt(12)
    r_sub = p_sub.add_run("Ishga qabul qilish to‘g‘risida")
    r_sub.bold = True
    r_sub.font.size = Pt(12)
    r_sub.font.name = 'Times New Roman'

    # 5. Asosiy band
    p_item = doc.add_paragraph()
    p_item.paragraph_format.line_spacing = 1.15
    p_item.paragraph_format.space_after = Pt(4)
    p_item.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    r_num = p_item.add_run("1   ")
    r_num.bold = True
    r_num.font.size = Pt(12)
    r_num.font.name = 'Times New Roman'

    r_fio = p_item.add_run("{{ employee_full_name_upper }}")
    r_fio.bold = True
    r_fio.font.size = Pt(12)
    r_fio.font.name = 'Times New Roman'

    r_body = p_item.add_run(" – {{ order_date }}dan {{ rate }} hajmda shtatlar jadvalida belgilangan oylik maosh bilan  {{ position }} lavozimiga ishga qabul qilinsin.")
    r_body.font.size = Pt(12)
    r_body.font.name = 'Times New Roman'

    # Ro'yxat nomeri
    p_rn = doc.add_paragraph()
    p_rn.paragraph_format.first_line_indent = Inches(0.4)
    p_rn.paragraph_format.space_after = Pt(3)
    r_rn_lbl = p_rn.add_run("Ro’yxat nomeri")
    r_rn_lbl.underline = True
    r_rn_lbl.font.size = Pt(12)
    r_rn_lbl.font.name = 'Times New Roman'
    r_rn_v = p_rn.add_run(" № {{ registry_number }}.")
    r_rn_v.font.size = Pt(12)
    r_rn_v.font.name = 'Times New Roman'

    # ASOS:
    p_as = doc.add_paragraph()
    p_as.paragraph_format.first_line_indent = Inches(0.4)
    p_as.paragraph_format.space_after = Pt(16)
    r_as_lbl = p_as.add_run("ASOS: ")
    r_as_lbl.bold = True
    r_as_lbl.font.size = Pt(12)
    r_as_lbl.font.name = 'Times New Roman'
    r_as_v = p_as.add_run("{{ employee_short_name }}ning arizasi va {{ order_date }}dagi {{ contract_number }}-son mehnat shartnomasi.")
    r_as_v.font.size = Pt(12)
    r_as_v.font.name = 'Times New Roman'

    # Bo'sh masofa
    p_sp2 = doc.add_paragraph()
    p_sp2.paragraph_format.space_after = Pt(20)

    # 6. Direktor imzosi
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.3)
    tbl2.columns[1].width = Inches(3.3)
    p_d_l = tbl2.cell(0, 0).paragraphs[0]
    p_d_l.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_dir = p_d_l.add_run("Direktor")
    r_dir.bold = True
    r_dir.underline = True
    r_dir.font.size = Pt(12)
    r_dir.font.name = 'Times New Roman'

    p_d_r = tbl2.cell(0, 1).paragraphs[0]
    p_d_r.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_sn = p_d_r.add_run("A’zamov")
    r_sn.bold = True
    r_sn.underline = True
    r_sn.font.size = Pt(12)
    r_sn.font.name = 'Times New Roman'
    r_in = p_d_r.add_run(" B.A.")
    r_in.bold = True
    r_in.font.size = Pt(12)
    r_in.font.name = 'Times New Roman'

    # Bo'sh masofa
    p_sp3 = doc.add_paragraph()
    p_sp3.paragraph_format.space_after = Pt(20)

    # 7. Tanishdim qismi
    p_ack = doc.add_paragraph()
    p_ack.paragraph_format.space_after = Pt(8)
    p_ack.add_run("Buyruq bilan tanishdim:").font.name = 'Times New Roman'

    tbl3 = doc.add_table(rows=1, cols=3)
    tbl3.columns[0].width = Inches(2.2)
    tbl3.columns[1].width = Inches(2.2)
    tbl3.columns[2].width = Inches(2.2)

    c_fio = tbl3.cell(0, 0).paragraphs[0]
    r_u_fio = c_fio.add_run("{{ employee_last_name }}")
    r_u_fio.underline = True
    r_u_fio.font.size = Pt(11)
    r_u_fio.font.name = 'Times New Roman'
    c_fio.add_run(" {{ employee_initials }}").font.name = 'Times New Roman'

    c_sig = tbl3.cell(0, 1).paragraphs[0]
    c_sig.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c_sig.add_run("__________").font.name = 'Times New Roman'

    c_dt = tbl3.cell(0, 2).paragraphs[0]
    c_dt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_sn_l = c_dt.add_run("sana")
    r_sn_l.underline = True
    r_sn_l.font.size = Pt(11)
    r_sn_l.font.name = 'Times New Roman'
    c_dt.add_run(" _____________").font.name = 'Times New Roman'

    return _doc_to_bytes(doc), "Namunaviy_Ishga_Qabul_Buyrug'i.docx"


def _sample_dismissal_order():
    """Ishdan bo'shatish buyrug'i namunaviy shabloni."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Ishdan bo'shatish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimida ishlab kelgan {{ employee_full_name }} "
        "{{ order_date }} dan o'z ixtiyori bilan ishdan bo'shatilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Ishdan_Boshatish_Buyrug'i.docx"


def _sample_transfer_order():
    """O'tkazish buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Boshqa lavozimga o'tkazish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ employee_full_name }} {{ order_date }} dan {{ position }} lavozimiga {{ department }} ga o'tkazilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Otkazish_Buyrug'i.docx"


def _sample_leave_order():
    """Ta'til buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Mehnat ta'tili berish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimidagi {{ employee_full_name }} ga "
        "{{ start_date }} dan {{ end_date }} gacha yillik mehnat ta'tili berilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Tatil_Buyrug'i.docx"


def _sample_trip_order():
    """Safar buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Xizmat safariga yuborish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimidagi {{ employee_full_name }} "
        "{{ start_date }} dan {{ end_date }} gacha xizmat safariga yuborilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Safar_Buyrug'i.docx"


def _sample_bonus_order():
    """Rag'batlantirish buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Rag'batlantirish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimidagi {{ employee_full_name }} "
        "{{ salary }} miqdorida bir martalik mukofot bilan rag'batlantirilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Ragbatlantirish_Buyrug'i.docx"


def _sample_disciplinary_order():
    """Intizomiy jazo buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Intizomiy jazo berish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimidagi {{ employee_full_name }} ga "
        "mehnat intizomini buzganligi uchun intizomiy jazo (hayfsan) berilsin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Intizomiy_Buyrug'i.docx"


def _sample_salary_order():
    """Ish haqini o'zgartirish buyrug'i."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    _add_styled_para(doc, "{{ org_name }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_styled_para(doc, "B U Y R U Q", bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("{{ order_date }}").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("№ {{ order_number }}").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Ish haqini o'zgartirish to'g'risida", italic=True, size=11)
    _add_styled_para(
        doc,
        "{{ department }} da {{ position }} lavozimidagi {{ employee_full_name }} ning "
        "lavozim ish haqini {{ order_date }} dan {{ salary }} miqdorida belgilansin.\n"
        "ASOS: {{ basis }}",
        size=12, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    doc.add_paragraph()
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.5)
    tbl2.columns[1].width = Inches(3.1)
    tbl2.cell(0, 0).paragraphs[0].add_run("{{ org_leader_title }}:").font.name = 'Times New Roman'
    p_sig = tbl2.cell(0, 1).paragraphs[0]
    p_sig.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_sig.add_run("________________ (Imzo)").font.name = 'Times New Roman'
    doc.add_paragraph()
    _add_styled_para(doc, "Buyruq bilan tanishdim: ________________ ({{ employee_short_name }})", size=11)
    return _doc_to_bytes(doc), "Namunaviy_Ish_Haqi_Buyrug'i.docx"


def _sample_contract():
    """Mehnat shartnomasi namunaviy shabloni."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    
    _add_styled_para(doc,
        "{{ contract_number }} -son MEHNAT SHARTNOMASI (KONTRAKТ)",
        bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER
    )
    
    tbl = doc.add_table(rows=1, cols=2)
    tbl.columns[0].width = Inches(3.3)
    tbl.columns[1].width = Inches(3.3)
    tbl.cell(0, 0).paragraphs[0].add_run("Toshkent shahri").font.name = 'Times New Roman'
    p_r = tbl.cell(0, 1).paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.add_run("{{ contract_date }}").font.name = 'Times New Roman'
    
    doc.add_paragraph()
    
    _add_styled_para(
        doc,
        "1. Korxona {{ org_name }} {{ org_leader_title }} nomidan, "
        "keyingi o'rinlarda \"Ish beruvchi\" deb ataladi va fuqaro {{ employee_full_name }} "
        "(keyingi o'rinlarda \"Xodim\" deb yuritiladi) mazkur shartnomani quyidagilar haqida tuzdilar:",
        size=11, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )

    _add_styled_para(
        doc,
        "2. Xodim {{ employee_full_name }} {{ org_name }} ga {{ position }} lavozimiga "
        "ishga qabul qilinadi.",
        size=11, indent=True
    )
    
    _add_styled_para(doc, "3. Shartnoma asosiy ish bo'yicha hisoblanadi.", size=11, indent=True)
    _add_styled_para(doc, "4. Shartnoma muddati: {{ contract_type_display }}.", size=11, indent=True)
    _add_styled_para(doc, "5. Shartnoma bo'yicha ish boshlanishi: {{ start_date }}.", size=11, indent=True)
    _add_styled_para(doc, "6. Sinov muddati: {{ probation_months }} oy.", size=11, indent=True)
    
    doc.add_paragraph()
    _add_styled_para(doc, "7. Xodimning majburiyatlari:", bold=True, size=11)
    _add_styled_para(doc, "a) mehnat va texnologiya intizomiga rioya qilish;\n"
        "b) ish beruvchining qonuniy farmoyishlarini bajarish;\n"
        "v) mehnatni muhofaza qilish, xavfsizlik texnikasi talablariga rioya qilish;\n"
        "g) lavozim yo'riqnomalariga rioya qilish.", size=11, indent=True)
    
    doc.add_paragraph()
    _add_styled_para(doc, "8. Ish beruvchining majburiyatlari:", bold=True, size=11)
    _add_styled_para(doc, "a) xodimning mehnatini tashkil etish;\n"
        "b) mehnat va ishlab chiqarish intizomini ta'minlash;\n"
        "v) ish haqini o'z vaqtida to'lash;\n"
        "g) xavfsiz va samarali mehnat uchun shart-sharoitlar yaratish.", size=11, indent=True)
    
    doc.add_paragraph()
    _add_styled_para(doc, "9. Ish kuni rejimi: {{ working_hours }}.", size=11, indent=True)
    
    doc.add_paragraph()
    _add_styled_para(doc, "10. Mehnatga haq to'lash:", bold=True, size=11)
    _add_styled_para(doc, "a) shtat jadvalidagi lavozim ish haqi: {{ salary }};\n"
        "b) amaldagi qonunga muvofiq qo'shimcha haq, ustama, kompensatsiyalar.", size=11, indent=True)
    
    _add_styled_para(doc, "11. Xodimga asosiy ta'til: {{ vacation_days }} kalendar kun.", size=11, indent=True)
    
    doc.add_paragraph()
    doc.add_paragraph()
    _add_styled_para(doc, "Tomonlarning manzillari va imzolari:", bold=True, size=11)
    
    tbl2 = doc.add_table(rows=1, cols=2)
    tbl2.columns[0].width = Inches(3.3)
    tbl2.columns[1].width = Inches(3.3)
    
    tbl2.cell(0, 0).paragraphs[0].add_run(
        "Xodim:\n{{ employee_full_name }}\nPasport: {{ passport }}\nPINFL: {{ pinfl }}\n"
        "Manzil: {{ address }}\n\n__________________ (imzo)"
    ).font.name = 'Times New Roman'
    
    tbl2.cell(0, 1).paragraphs[0].add_run(
        "Ish beruvchi:\n{{ org_name }}\n{{ org_leader_title }}\n\n"
        "__________________ (imzo)"
    ).font.name = 'Times New Roman'
    
    return _doc_to_bytes(doc), "Namunaviy_Mehnat_Shartnomasi.docx"


def _sample_job_description():
    """Lavozim yo'riqnomasi namunaviy shabloni."""
    doc = _make_doc_with_margins()
    _add_info_box(doc)
    
    tbl_appr = doc.add_table(rows=1, cols=2)
    tbl_appr.columns[0].width = Inches(3.3)
    tbl_appr.columns[1].width = Inches(3.3)
    p_appr = tbl_appr.cell(0, 1).paragraphs[0]
    p_appr.add_run(
        "TASDIQLAYMAN\n{{ org_name }}\n{{ org_leader_title }}\n"
        "_________________ (Imzo)"
    ).font.name = 'Times New Roman'
    
    doc.add_paragraph()
    _add_styled_para(doc, "LAVOZIM YO'RIQNOMASI\n{{ position }}", bold=True, size=14, align=WD_ALIGN_PARAGRAPH.CENTER)
    
    doc.add_paragraph()
    _add_styled_para(doc, "1. UMUMIY QOIDALAR", bold=True, size=11)
    _add_styled_para(
        doc,
        "1.1. Mazkur lavozim yo'riqnomasi {{ department }} bo'limining {{ position }} "
        "lavozimidagi xodimning huquq va majburiyatlarini belgilaydi.\n"
        "1.2. Xodim o'z faoliyatida O'zbekiston Respublikasi qonunlari, korxona ustavi va ichki "
        "mehnat tartibi qoidalariga amal qiladi.\n"
        "1.3. Xodim bevosita bo'lim rahbariga bo'ysunadi.",
        size=11, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    
    _add_styled_para(doc, "2. MALAKA TALABLARI", bold=True, size=11)
    _add_styled_para(
        doc,
        "2.1. Tegishli mutaxassislik bo'yicha oliy yoki o'rta-maxsus ma'lumot.\n"
        "2.2. O'z sohasi bo'yicha kamida 1 yillik ish tajribasi.",
        size=11, indent=True
    )
    
    _add_styled_para(doc, "3. LAVOZIM MAJBURIYATLARI", bold=True, size=11)
    _add_styled_para(
        doc,
        "3.1. O'z xizmat vazifalarini o'z vaqtida va sifatli bajarish.\n"
        "3.2. Mehnat intizomiga rioya qilish.\n"
        "3.3. Rahbariyat topshiriqlarini bajarish.",
        size=11, indent=True
    )
    
    _add_styled_para(doc, "4. HUQUQLAR VA JAVOBGARLIK", bold=True, size=11)
    _add_styled_para(
        doc,
        "4.1. Xodim zarur axborot va hujjatlarni talab qilish huquqiga ega.\n"
        "4.2. Xodim o'z vazifalarini bajarmaganligi uchun javobgardir.",
        size=11, indent=True
    )
    
    doc.add_paragraph()
    doc.add_paragraph()
    _add_styled_para(
        doc,
        "Lavozim yo'riqnomasi bilan tanishdim va nusxasini oldim:\n"
        "Xodim: _________________ ({{ employee_short_name }})",
        size=11
    )
    
    return _doc_to_bytes(doc), "Namunaviy_Lavozim_Yoriqnomasi.docx"
