"""Lotin <-> kirill (o'zbek tili) o'giruvchi va uni web sahifa, Word va Excel hujjatlarga qo'llash.

Til sozlamasi (CompanySettings.document_script):
  LATIN    — hamma narsa o'zbek tilida, lotin yozuvida;
  CYRILLIC — hamma narsa o'zbek tilida, kirill yozuvida (til o'zgarmaydi, faqat harflar).

Matn qaysi yozuvda kiritilgan bo'lishidan qat'i nazar, tanlangan yozuvga keltiriladi."""

import html as _html
import io
import re

LATIN, CYRILLIC = 'LATIN', 'CYRILLIC'

_APOS = "'’‘ʻʼ`´"
_APOS_RE = re.compile("[" + re.escape(_APOS) + "]")

# Qisqartma va maxsus so'zlar (kirill varianti). Kalit — kichik harfda.
_LAT2CYR_EXCEPTIONS = {
    'mchj': 'МЧЖ', 'ooo': 'ООО', 'stir': 'СТИР', 'jshshir': 'ЖШШИР', 'pinfl': 'ПИНФЛ', 'inps': 'ИНПС',
    'iib': 'ИИБ', 'iiv': 'ИИВ', 'aup': 'АУП', 'hr': 'ҲР', 'id': 'ИД', 'ok': 'ОК', 'pdf': 'ПДФ',
    'excel': 'Эксел', 'word': 'Ворд', 'docx': 'docx', 'xlsx': 'xlsx',
}

_L2C = {
    'a': 'а', 'b': 'б', 'd': 'д', 'f': 'ф', 'g': 'г', 'h': 'ҳ', 'i': 'и', 'j': 'ж', 'k': 'к', 'l': 'л',
    'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'q': 'қ', 'r': 'р', 's': 'с', 't': 'т', 'u': 'у', 'v': 'в',
    'w': 'в', 'x': 'х', 'y': 'й', 'z': 'з', 'c': 'ц', 'e': 'е',
}
_VOWELS = set('aeiouаеёиоуўэюя')

_C2L = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ё': 'yo', 'ж': 'j', 'з': 'z', 'и': 'i', 'й': 'y',
    'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'x', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sh', 'ъ': "'", 'ь': '', 'ы': 'i',
    'э': 'e', 'ю': 'yu', 'я': 'ya', 'ў': "o'", 'қ': 'q', 'ғ': "g'", 'ҳ': 'h',
}
_CYR2LAT_EXCEPTIONS = {'цех': 'sex', 'Цех': 'Sex', 'ЦЕХ': 'SEX'}

_LAT_WORD = re.compile(r"[A-Za-z](?:[A-Za-z" + re.escape(_APOS) + r"]*[A-Za-z])?")
_CYR_WORD = re.compile(r"[Ѐ-ӿ]+")
_KEEP = re.compile(r"[^\s<>\"']*@[^\s<>\"']+|https?://[^\s<>\"']+|www\.[^\s<>\"']+")


def _case(src_char, out):
    return out.upper() if src_char.isupper() else out


def _lat_word_to_cyr(w: str) -> str:
    exc = _LAT2CYR_EXCEPTIONS.get(w.lower())
    if exc:
        return exc
    w = _APOS_RE.sub("'", w)
    out = []
    i, n = 0, len(w)
    while i < n:
        ch = w[i]
        low = ch.lower()
        nxt = w[i + 1].lower() if i + 1 < n else ''
        nxt2 = w[i + 2] if i + 2 < n else ''
        if low in 'og' and nxt == "'":
            out.append(_case(ch, 'ў' if low == 'o' else 'ғ'))
            i += 2
            continue
        if low == 's' and nxt == 'h':
            out.append(_case(ch, 'ш')); i += 2; continue
        if low == 'c' and nxt == 'h':
            out.append(_case(ch, 'ч')); i += 2; continue
        if low == 'y' and nxt in ('o', 'u', 'a', 'e'):
            if nxt == 'o' and nxt2 == "'":
                out.append(_case(ch, 'й')); i += 1; continue      # yo'l -> йўл
            out.append(_case(ch, {'o': 'ё', 'u': 'ю', 'a': 'я', 'e': 'е'}[nxt]))
            i += 2
            continue
        if low == 'e':
            prev = out[-1].lower() if out else ''
            out.append(_case(ch, 'э' if (not out or prev in _VOWELS) else 'е'))
            i += 1
            continue
        if ch == "'":
            prev_is_letter = bool(out) and out[-1].isalpha()
            next_is_letter = i + 1 < n and w[i + 1].isalpha()
            out.append(('Ъ' if out[-1].isupper() and w[i + 1].isupper() else 'ъ') if prev_is_letter and next_is_letter else "'")
            i += 1
            continue
        out.append(_case(ch, _L2C.get(low, ch)))
        i += 1
    return ''.join(out)


def _cyr_word_to_lat(w: str) -> str:
    if w in _CYR2LAT_EXCEPTIONS:
        return _CYR2LAT_EXCEPTIONS[w]
    upper_word = len(w) > 1 and w.isupper()
    out = []
    for i, ch in enumerate(w):
        low = ch.lower()
        if low == 'е':
            prev = w[i - 1].lower() if i else ''
            lat = 'ye' if (i == 0 or prev in _VOWELS or prev in 'ъь') else 'e'
        else:
            lat = _C2L.get(low)
            if lat is None:
                out.append(ch)
                continue
        if upper_word:
            lat = lat.upper()
        elif ch.isupper() and lat:
            lat = lat[0].upper() + lat[1:]
        out.append(lat)
    return ''.join(out)


def _protect(text: str, protect):
    """Elektron pochta, havola va himoyalangan iboralarni (masalan, korxona nomi) vaqtincha chetga olib qo'yadi."""
    saved = []

    def stash(m):
        saved.append(m.group(0))
        return f"{len(saved) - 1}"

    for phrase in protect or ():
        if phrase:
            flags = 0 if phrase.isupper() else re.IGNORECASE      # KATTA HARFLI brend so'zlari — aniq moslik (ismlarga tegmaslik uchun)
            pattern = re.escape(phrase)
            if ' ' not in phrase:
                pattern = r'(?<![A-Za-z])' + pattern + r'(?![A-Za-z])'
            text = re.sub(pattern, stash, text, flags=flags)
    text = _KEEP.sub(stash, text)
    return text, saved


def _restore(text: str, saved):
    return re.sub("(\\d+)", lambda m: saved[int(m.group(1))], text)


def convert_text(text: str, mode: str, protect=()) -> str:
    """Matnni tanlangan yozuvga (LATIN/CYRILLIC) keltiradi."""
    if not text:
        return text
    if mode == CYRILLIC and not re.search('[A-Za-z]', text):
        return text
    if mode == LATIN and not _CYR_WORD.search(text):
        return text
    text, saved = _protect(text, protect)
    if mode == CYRILLIC:
        def lat(m):
            s, e = m.start(), m.end()
            before = text[s - 1] if s else ''
            after = text[e] if e < len(text) else ''
            # raqam bilan yopishgan kodlar (AA1234567, TAB-0001, 12-A) o'zgarmaydi
            word = m.group(0)
            short_code = len(word) <= 3 and word.isupper()
            if before.isdigit() or after.isdigit() \
                    or (short_code and before == '-' and s > 1 and text[s - 2].isdigit()) \
                    or (word.isupper() and after == '-' and e + 1 < len(text) and text[e + 1].isdigit()):
                return word
            return _lat_word_to_cyr(m.group(0))
        text = _LAT_WORD.sub(lat, text)
    else:
        text = _CYR_WORD.sub(lambda m: _cyr_word_to_lat(m.group(0)), text)
    return _restore(text, saved)


# ---------------------------------------------------------------- sozlama
def get_script_mode() -> str:
    """Joriy yozuv (kesh bilan — har so'rovda bazaga murojaat qilmaslik uchun)."""
    from django.core.cache import cache
    mode = cache.get('hr_document_script')
    if mode is None:
        try:
            from apps.core.models import CompanySettings
            mode = CompanySettings.get_settings().document_script or LATIN
        except Exception:
            mode = LATIN
        cache.set('hr_document_script', mode, 3600)
    return mode


def reset_script_cache():
    from django.core.cache import cache
    cache.delete('hr_document_script')


def protected_phrases():
    """O'zgartirilmaydigan iboralar: korxona nomi (brend)."""
    try:
        from apps.core.models import CompanySettings
        name = CompanySettings.get_settings().org_name or ''
    except Exception:
        return ()
    m = re.search(r'["“«]\s*(.+?)\s*["”»]', name)
    phrase = m.group(1) if m else ''
    if not phrase:
        return ()
    words = tuple(w for w in phrase.split() if phrase.isupper() and len(w) > 2)
    return (phrase,) + words


# ---------------------------------------------------------------- HTML
_HTML_SPLIT = re.compile(
    r'(<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>|<textarea\b.*?</textarea\s*>|<[^>]*>)',
    re.DOTALL | re.IGNORECASE)
_ATTR = re.compile(r'''\b(title|placeholder|alt|aria-label|data-bs-original-title|label)\s*=\s*(")(.*?)\2''', re.IGNORECASE | re.DOTALL)
_BTN_VALUE = re.compile(r'''(<input\b[^>]*\btype\s*=\s*["'](?:submit|button)["'][^>]*\bvalue\s*=\s*")(.*?)(")''', re.IGNORECASE | re.DOTALL)


def convert_html(markup: str, mode: str, protect=()) -> str:
    parts = _HTML_SPLIT.split(markup)
    for i, part in enumerate(parts):
        if not part:
            continue
        if part.startswith('<'):
            low = part[:9].lower()
            if low.startswith(('<!--', '<script', '<style', '<textarea')):
                continue
            def attr(m, mode=mode):
                value = _html.unescape(m.group(3))
                return f'{m.group(1)}={m.group(2)}{_html.escape(convert_text(value, mode, protect), quote=True)}{m.group(2)}'
            part = _ATTR.sub(attr, part)
            part = _BTN_VALUE.sub(lambda m: m.group(1) + _html.escape(convert_text(_html.unescape(m.group(2)), mode, protect), quote=True) + m.group(3), part)
            parts[i] = part
        else:
            parts[i] = _html.escape(convert_text(_html.unescape(part), mode, protect), quote=False)
    return ''.join(parts)


# ---------------------------------------------------------------- Word
def _convert_paragraph(p, mode, protect):
    runs = list(p.runs)
    if not runs:
        return
    texts = [r.text for r in runs]
    full = ''.join(texts)
    if not full.strip():
        return
    converted_full = convert_text(full, mode, protect)
    if converted_full == full:
        return
    if len(runs) == 1:
        runs[0].text = converted_full
        return
    # run chegaralari: har bir so'z (va ajratgich) o'z boshlangan run'iga yoziladi
    bounds, pos = [], 0
    for t in texts:
        bounds.append((pos, pos + len(t)))
        pos += len(t)

    def run_of(index):
        for ri, (s, e) in enumerate(bounds):
            if s <= index < e:
                return ri
        return len(runs) - 1

    pieces = [[] for _ in runs]
    for m in re.finditer(r"[A-Za-zЀ-ӿ](?:[A-Za-zЀ-ӿ" + re.escape(_APOS) + r"]*[A-Za-zЀ-ӿ])?|[^A-Za-zЀ-ӿ]+", full):
        s, e = m.start(), m.end()
        conv = convert_text(m.group(0), mode, protect) if re.match(r"[A-Za-zЀ-ӿ]", m.group(0)) else m.group(0)
        first_run, last_run = run_of(s), run_of(e - 1)
        if first_run == last_run:
            pieces[first_run].append(conv)
        elif re.match(r"[A-Za-zЀ-ӿ]", m.group(0)):
            pieces[first_run].append(conv)                  # so'z run chegarasidan o'tgan: butunlay birinchi run'ga
        else:
            for ri in range(first_run, last_run + 1):       # bo'shliq/ajratgichlar — o'z run'larida qoladi
                s2, e2 = bounds[ri]
                pieces[ri].append(full[max(s, s2):min(e, e2)])
    for r, segs in zip(runs, pieces):
        r.text = ''.join(segs)


def convert_docx_bytes(data: bytes, mode: str, protect=None) -> bytes:
    import docx
    protect = protected_phrases() if protect is None else protect
    d = docx.Document(io.BytesIO(data))

    def walk_paragraphs(container):
        for p in container.paragraphs:
            yield p
        for table in getattr(container, 'tables', []):
            seen = []
            for row in table.rows:
                for cell in row.cells:
                    if any(cell._tc is t for t in seen):      # birlashtirilgan kataklar bir marta ishlanadi
                        continue
                    seen.append(cell._tc)
                    yield from walk_paragraphs(cell)

    for p in walk_paragraphs(d):
        _convert_paragraph(p, mode, protect)
    for section in d.sections:
        for part in (section.header, section.footer):
            for p in walk_paragraphs(part):
                _convert_paragraph(p, mode, protect)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def localize_docx(data: bytes) -> bytes:
    """Hujjat baytlarini joriy sozlamadagi yozuvga keltiradi (xato bo'lsa — asl holida qaytaradi)."""
    try:
        return convert_docx_bytes(data, get_script_mode())
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Hujjatni yozuvga keltirishda xatolik")
        return data


# ---------------------------------------------------------------- Excel
def convert_xlsx_bytes(data: bytes, mode: str, protect=None) -> bytes:
    from openpyxl import load_workbook
    protect = protected_phrases() if protect is None else protect
    wb = load_workbook(io.BytesIO(data))
    for ws in wb.worksheets:
        ws.title = convert_text(ws.title, mode, protect)[:31]
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and not cell.value.startswith('='):
                    cell.value = convert_text(cell.value, mode, protect)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def localize_xlsx(data: bytes) -> bytes:
    try:
        return convert_xlsx_bytes(data, get_script_mode())
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Excel faylni yozuvga keltirishda xatolik")
        return data
