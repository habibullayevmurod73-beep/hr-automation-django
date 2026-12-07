"""Lotin/kirill yozuv sozlamasi va zaxira nusxa (backup/restore) testlari."""

import datetime
import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

import docx
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core import backup
from apps.core.models import CompanySettings
from apps.core.translit import (
    CYRILLIC, LATIN, convert_docx_bytes, convert_html, convert_text, convert_xlsx_bytes,
)


class TransliterationTests(TestCase):
    def test_latin_to_cyrillic_samples(self):
        cases = {
            "Ishga qabul qilish to‘g‘risida": "Ишга қабул қилиш тўғрисида",
            "Mehnat shartnomasi": "Меҳнат шартномаси",
            "Bo'lim va Lavozimlar": "Бўлим ва Лавозимлар",
            "Ta'til, ma'lumot": "Таътил, маълумот",
            "Hisobxona": "Ҳисобхона",
            "yaxshi yo'l yoz yulduz Yelimlash": "яхши йўл ёз юлдуз Елимлаш",
            "ESHQULOV ZARIF XOLMUROD O‘G‘LI": "ЭШҚУЛОВ ЗАРИФ ХОЛМУРОД ЎҒЛИ",
            "Energetik": "Энергетик",
            "Chilonzor tumani, Toshkent shahar": "Чилонзор тумани, Тошкент шаҳар",
            "F.I.Sh.": "Ф.И.Ш.",
            "JShShIR (PINFL)": "ЖШШИР (ПИНФЛ)",
        }
        for src, expected in cases.items():
            self.assertEqual(convert_text(src, CYRILLIC), expected, src)

    def test_codes_emails_and_brand_are_kept(self):
        text = 'AA1234567 TAB-0001 xodim@example.uz https://x.uz/a "NAMUNA PLAST INVEST PACKAGE PRODUCE" MChJ'
        out = convert_text(text, CYRILLIC, ('NAMUNA PLAST INVEST PACKAGE PRODUCE',))
        self.assertEqual(out, 'AA1234567 TAB-0001 xodim@example.uz https://x.uz/a "NAMUNA PLAST INVEST PACKAGE PRODUCE" МЧЖ')

    def test_cyrillic_to_latin(self):
        cases = {"Қоғоз, картон елимловчи": "Qog'oz, karton yelimlovchi", "Меҳнат шартномаси": "Mehnat shartnomasi",
                 "Таъмирловчи-чилангар": "Ta'mirlovchi-chilangar", "ЎРТАЧИРЧИҚ ТУМАНИ": "O'RTACHIRCHIQ TUMANI",
                 "Ишлаб чиқариш цех бошлиғи": "Ishlab chiqarish sex boshlig'i"}
        for src, expected in cases.items():
            self.assertEqual(convert_text(src, LATIN), expected, src)

    def test_html_text_and_attributes_converted_but_scripts_and_values_kept(self):
        html = ('<p title="Bo&#x27;lim">Xodimlar ro&#x27;yxati</p><script>var a = "Salom";</script>'
                '<input type="text" value="Karimov" placeholder="Familiyasi"><textarea>Izoh</textarea>')
        out = convert_html(html, CYRILLIC)
        self.assertIn('Ходимлар рўйхати', out)
        self.assertIn('title="Бўлим"', out)
        self.assertIn('placeholder="Фамилияси"', out)
        self.assertIn('var a = "Salom";', out)
        self.assertIn('value="Karimov"', out)
        self.assertIn('<textarea>Izoh</textarea>', out)

    def test_docx_conversion_keeps_formatting_across_runs(self):
        d = docx.Document()
        p = d.add_paragraph()
        r1 = p.add_run('Ishga qab')
        r1.bold = True
        p.add_run('ul qilish to‘g‘risida')
        buf = io.BytesIO()
        d.save(buf)
        cyr = convert_docx_bytes(buf.getvalue(), CYRILLIC, ())
        self.assertEqual(docx.Document(io.BytesIO(cyr)).paragraphs[0].text, 'Ишга қабул қилиш тўғрисида')
        back = docx.Document(io.BytesIO(convert_docx_bytes(cyr, LATIN, ())))
        self.assertIn('Ishga qabul', back.paragraphs[0].text)

    def test_xlsx_conversion(self):
        from openpyxl import Workbook, load_workbook
        wb = Workbook()
        ws = wb.active
        ws.title = 'Xodimlar'
        ws['A1'] = 'Oylik maosh'
        ws['A2'] = 1950000
        buf = io.BytesIO()
        wb.save(buf)
        out = load_workbook(io.BytesIO(convert_xlsx_bytes(buf.getvalue(), CYRILLIC, ()))).active
        self.assertEqual((out.title, out['A1'].value, out['A2'].value), ('Ходимлар', 'Ойлик маош', 1950000))


class ScriptSettingTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user(username='sc_admin', password='TestPassword123!', role='ADMIN')
        self.client.login(username='sc_admin', password='TestPassword123!')

    def tearDown(self):
        cache.clear()

    def _save(self, script):
        return self.client.post(reverse('settings'), {
            'org_name': '"Test Kompaniya" МЧЖ', 'document_script': script,
            'default_vacation_days': '21', 'default_probation_months': '3'})

    def test_pages_follow_selected_script(self):
        self.assertContains(self.client.get(reverse('employee_list')), 'Xodimlar')
        self.assertEqual(self._save('CYRILLIC').status_code, 302)
        self.assertEqual(CompanySettings.get_settings().document_script, 'CYRILLIC')
        page = self.client.get(reverse('employee_list'))
        self.assertContains(page, 'Ходимлар')
        self.assertNotContains(page, 'Xodimlar bazasi')
        self._save('LATIN')
        self.assertContains(self.client.get(reverse('employee_list')), 'Xodimlar')

    def test_generated_documents_follow_script(self):
        from apps.employees.models import Employee
        from apps.orders.models import Order
        from apps.orders.services import generate_order_docx
        cs = CompanySettings.get_settings()
        cs.document_script = 'CYRILLIC'
        cs.save()
        cache.clear()
        emp = Employee.objects.create(
            first_name='Ali', last_name='Valiyev', birth_date=datetime.date(1990, 1, 1), passport_series_number='AA1234567',
            pinfl='12345678901234', address_residential='x', phone='x', hire_date=datetime.date(2025, 7, 1))
        order = Order.objects.create(order_type='TRIP', order_number='1', order_date=datetime.date(2026, 10, 5),
                                     start_date=datetime.date(2026, 10, 6), employee=emp, basis='ariza', status='APPROVED')
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            generate_order_docx(order)
            order.refresh_from_db()
            with order.generated_docx.open('rb') as f:
                text = '\n'.join(p.text for p in docx.Document(f).paragraphs)
        self.assertIn('БУЙРУҚ № 1', text)
        self.assertIn('ВАЛИЕВ АЛИ', text)
        self.assertNotIn('Buyruq', text)


class BackupTests(TestCase):
    """Zaxira: bazaning izchil nusxasi + media; tashqi zaxiradan tiklash."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.media = root / 'media'
        (self.media / 'templates').mkdir(parents=True)
        (self.media / 'templates' / 'a.docx').write_bytes(b'ORIGINAL')
        self.db = root / 'live.sqlite3'
        conn = sqlite3.connect(self.db)
        conn.executescript("CREATE TABLE employees_employee(id INTEGER PRIMARY KEY, name TEXT);"
                           "CREATE TABLE orders_order(id INTEGER PRIMARY KEY); CREATE TABLE orders_contract(id INTEGER PRIMARY KEY);"
                           "INSERT INTO employees_employee(name) VALUES ('Ali'), ('Vali');")
        conn.commit()
        conn.close()
        self.out = root / 'backups'
        ov = override_settings(MEDIA_ROOT=str(self.media), BACKUP_DIR=str(self.out))
        ov.enable()
        self.addCleanup(ov.disable)
        original = backup.db_path
        backup.db_path = lambda: self.db
        self.addCleanup(setattr, backup, 'db_path', original)

    def test_backup_contains_db_media_and_manifest(self):
        path = backup.create_backup('manual')
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            manifest = json.loads(zf.read('manifest.json'))
        self.assertIn('db.sqlite3', names)
        self.assertIn('media/templates/a.docx', names)
        self.assertEqual(manifest['counts']['employees_employee'], 2)
        self.assertTrue(backup.NAME_RE.match(path.name))

    def test_restore_brings_back_deleted_data_and_files(self):
        path = backup.create_backup('manual')
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM employees_employee")
        conn.commit()
        conn.close()
        (self.media / 'templates' / 'a.docx').write_bytes(b'BROKEN')
        with mock.patch('django.core.management.call_command'):
            result = backup.restore_backup(str(path))
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM employees_employee").fetchone()[0], 2)
        conn.close()
        self.assertEqual((self.media / 'templates' / 'a.docx').read_bytes(), b'ORIGINAL')
        self.assertTrue(result['safety_backup'].startswith('hr_backup_pre-restore_'))
        self.assertTrue(any(b['kind'] == 'pre-restore' for b in backup.list_backups()))

    def test_invalid_or_malicious_zip_is_rejected(self):
        bad = Path(self.tmp.name) / 'bad.zip'
        with zipfile.ZipFile(bad, 'w') as zf:
            zf.writestr('hello.txt', 'x')
        with self.assertRaises(backup.BackupError):
            backup.restore_backup(str(bad))
        evil = Path(self.tmp.name) / 'evil.zip'
        with zipfile.ZipFile(evil, 'w') as zf:
            zf.writestr('db.sqlite3', b'x')
            zf.writestr('manifest.json', json.dumps({'app': 'hr-yordamchisi'}))
            zf.writestr('media/../../evil.txt', 'x')
        with self.assertRaises(backup.BackupError):
            backup.restore_backup(str(evil))

    def test_daily_backup_runs_once_and_prunes_old_auto_backups(self):
        self.assertTrue(backup.ensure_daily_backup())
        self.assertFalse(backup.ensure_daily_backup())            # bugun allaqachon olingan
        for i in range(35):
            (self.out / f'hr_backup_auto_2020{(i // 28) + 1:02d}{(i % 28) + 1:02d}_000000.zip').write_bytes(b'x')
        backup.prune()
        self.assertEqual(len([b for b in backup.list_backups() if b['kind'] == 'auto']), backup.KEEP_AUTO)


class BackupViewTests(TestCase):
    def setUp(self):
        User.objects.create_user(username='bk_admin', password='TestPassword123!', role='ADMIN')
        User.objects.create_user(username='bk_hr', password='TestPassword123!', role='HR')

    def test_only_admin_and_confirmation_required(self):
        self.client.login(username='bk_hr', password='TestPassword123!')
        self.assertNotEqual(self.client.post(reverse('backup_now')).status_code, 200)
        self.client.logout()
        self.client.login(username='bk_admin', password='TestPassword123!')
        self.assertEqual(self.client.post(reverse('backup_restore'), {'confirm': 'no'}).status_code, 302)
        self.assertEqual(self.client.get(reverse('backup_download', args=['passwd.zip'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('settings')).status_code, 200)
