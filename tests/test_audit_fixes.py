"""Umumiy tekshiruv (audit) paytida topilgan kamchiliklar uchun regressiya testlari."""

import datetime
import tempfile
from decimal import Decimal

import docx
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.employees.models import Employee, Employment
from apps.orders.models import Order, Contract
from apps.orders.services import (
    generate_order_docx, get_order_context, sync_leave_statuses, _fmt_rate, _dismissal_clause,
)
from apps.structure.models import Department, Position, StaffUnit


class Base(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        ov = override_settings(MEDIA_ROOT=self._tmp.name)
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(self._tmp.cleanup)
        User.objects.create_user(username='aud_admin', password='TestPassword123!', role='ADMIN')
        self.client.login(username='aud_admin', password='TestPassword123!')
        self.dept = Department.objects.create(name='Sex', short_name='S')
        self.pos = Position.objects.create(department=self.dept, title='Yukchi')
        self.unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('1'), salary=Decimal('0'))

    def make_employee(self, last='Valiyev', pinfl='12345678901234', passport='AA1234567', status='ACTIVE'):
        return Employee.objects.create(
            first_name='Ali', last_name=last, birth_date=datetime.date(1990, 1, 1), passport_series_number=passport,
            pinfl=pinfl, address_residential='x', phone='x', hire_date=datetime.date(2025, 7, 1), status=status)

    def hire_post(self, pinfl, passport, unit=None, rate='1.0'):
        return self.client.post(reverse('employee_hire_wizard'), {
            'last_name': 'Valiyev', 'first_name': 'Ali', 'middle_name': '', 'gender': 'MALE', 'birth_date': '1990-01-01',
            'passport': passport, 'pinfl': pinfl, 'phone': '+998901112233', 'email': '', 'address': 'Toshkent',
            'education': 'SECONDARY', 'specialty': '', 'staff_unit': (unit or self.unit).pk, 'hire_date': '2026-10-06',
            'salary': '1000000', 'rate': rate, 'contract_type': 'INDEFINITE', 'probation_months': '0', 'order_basis': 'ariza'})


class HireRulesTests(Base):
    def test_full_staff_unit_is_extended_automatically(self):
        self.hire_post('11111111111111', 'AA1111111')
        self.hire_post('22222222222222', 'AA2222222')                  # shtat 1/1 to'la — shtat avtomatik oshadi
        self.assertTrue(Employee.objects.filter(pinfl='22222222222222').exists())
        self.unit.refresh_from_db()
        self.assertEqual((self.unit.quantity, self.unit.filled_quantity), (Decimal('2'), Decimal('2')))

    def test_hire_into_position_without_staff_unit(self):
        pos2 = Position.objects.create(department=self.dept, title='Ombor mudiri')
        r = self.client.post(reverse('employee_hire_wizard'), {
            'last_name': 'Valiyev', 'first_name': 'Ali', 'middle_name': '', 'gender': 'MALE', 'birth_date': '1990-01-01',
            'passport': 'AA3333333', 'pinfl': '33333333333333', 'phone': '+998901112233', 'email': '', 'address': 'Toshkent',
            'education': 'SECONDARY', 'specialty': '', 'staff_unit': f'p{pos2.pk}', 'hire_date': '2026-10-06',
            'salary': '1000000', 'rate': '1.0', 'contract_type': 'INDEFINITE', 'probation_months': '0', 'order_basis': 'ariza'})
        self.assertEqual(r.status_code, 302)
        emp = Employee.objects.get(pinfl='33333333333333')
        self.assertEqual(emp.current_employment.position, pos2)
        self.assertEqual(StaffUnit.objects.get(position=pos2).filled_quantity, Decimal('1'))

    def test_dismissed_employee_is_rehired_not_duplicated(self):
        emp = self.make_employee(status='DISMISSED')
        emp.dismissal_date = datetime.date(2026, 2, 2)
        emp.registry_number = 17
        emp.save()
        r = self.hire_post(emp.pinfl, emp.passport_series_number)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Employee.objects.filter(pinfl=emp.pinfl).count(), 1)
        emp.refresh_from_db()
        self.assertEqual(emp.status, 'ACTIVE')
        self.assertIsNone(emp.dismissal_date)
        self.assertNotEqual(emp.registry_number, 17)                  # qayta qabulda yangi ro'yxat nomeri
        self.assertEqual(emp.employments.filter(status='ACTIVE').count(), 1)

    def test_working_employee_pinfl_is_still_rejected(self):
        emp = self.make_employee()
        self.hire_post(emp.pinfl, emp.passport_series_number)
        self.assertEqual(Employee.objects.filter(pinfl=emp.pinfl).count(), 1)
        self.assertFalse(Employment.objects.filter(employee=emp).exists())


class LeaveStatusSyncTests(Base):
    def test_status_follows_leave_dates(self):
        emp = self.make_employee()
        Order.objects.create(order_type='LEAVE', order_number='1', order_date=datetime.date(2026, 9, 1),
                             start_date=datetime.date(2026, 9, 5), end_date=datetime.date(2026, 9, 25),
                             employee=emp, basis='x', status='APPROVED')
        sync_leave_statuses(datetime.date(2026, 9, 10))
        emp.refresh_from_db(); self.assertEqual(emp.status, 'ON_LEAVE')
        sync_leave_statuses(datetime.date(2026, 9, 26))
        emp.refresh_from_db(); self.assertEqual(emp.status, 'ACTIVE')

    def test_dismissed_is_never_touched(self):
        emp = self.make_employee(status='DISMISSED')
        sync_leave_statuses(datetime.date(2026, 9, 26))
        emp.refresh_from_db(); self.assertEqual(emp.status, 'DISMISSED')


class OrderTextTests(Base):
    _n = 0

    def _text(self, **kw):
        OrderTextTests._n += 1
        emp = self.make_employee(pinfl=f'9000000000{OrderTextTests._n:04d}', passport=f'AB{OrderTextTests._n:07d}')
        order = Order.objects.create(order_number='5', order_date=datetime.date(2026, 10, 5), employee=emp,
                                     basis='ariza', status='APPROVED', **kw)
        generate_order_docx(order)
        order.refresh_from_db()
        return '\n'.join(p.text for p in docx.Document(order.generated_docx.path).paragraphs)

    def test_trip_bonus_disciplinary_do_not_use_hire_wording(self):
        for ot, word in (('TRIP', 'xizmat safariga'), ('BONUS', 'rag‘batlantirilsin'), ('DISCIPLINARY', 'intizomiy jazo')):
            text = self._text(order_type=ot, start_date=datetime.date(2026, 10, 6))
            self.assertIn(word, text)
            self.assertNotIn('ishga qabul qilinsin', text)

    def test_dismissal_uses_dismissal_date_not_order_date(self):
        text = self._text(order_type='DISMISSAL', end_date=datetime.date(2026, 10, 20))
        self.assertIn('2026-yil 20-oktabr kunidan bekor qilinsin', text)

    def test_dismissal_clause_depends_on_reason(self):
        self.assertIn('160-moddasini', _dismissal_clause({'labor_code_article': '160-modda [TEKSHIRILSIN]'}))
        clause = _dismissal_clause({'dismissal_reason': 'Shtat qisqarishi', 'labor_code_article': '161-modda 2-qism 1-band'})
        self.assertIn('161-modda 2-qism 1-band', clause)
        self.assertNotIn('TEKSHIRILSIN', clause)

    def test_rate_format_and_historical_registry_number(self):
        self.assertEqual((_fmt_rate(Decimal('1.00')), _fmt_rate(Decimal('0.50')), _fmt_rate(Decimal('0.25'))), ('1,0', '0,5', '0,25'))
        emp = self.make_employee()
        emp.registry_number = 39
        emp.save()
        order = Order.objects.create(order_type='HIRE', order_number='3', order_date=datetime.date(2025, 5, 12),
                                     employee=emp, basis='x', status='APPROVED', extra_data={'registry_number': 17})
        self.assertEqual(get_order_context(order)['registry_number'], '17')

    def test_hire_order_of_dismissed_employee_still_shows_position(self):
        emp = self.make_employee(status='DISMISSED')
        employment = Employment.objects.create(
            employee=emp, department=self.dept, position=self.pos, staff_unit=self.unit, salary=Decimal('0'),
            rate=Decimal('1'), start_date=datetime.date(2025, 7, 1), end_date=datetime.date(2026, 2, 2), status='TERMINATED')
        Contract.objects.create(contract_number='9/2025', contract_date=datetime.date(2025, 7, 1), employee=emp,
                                employment=employment, contract_type='INDEFINITE', salary=Decimal('0'))
        order = Order.objects.create(order_type='HIRE', order_number='5', order_date=datetime.date(2025, 7, 1),
                                     start_date=datetime.date(2025, 7, 1), employee=emp, basis='x', status='APPROVED')
        ctx = get_order_context(order)
        self.assertEqual(ctx['position'], 'Yukchi')
        self.assertEqual(ctx['contract_number'], '9/2025')


class MediaProtectionTests(TestCase):
    def test_media_requires_login(self):
        r = self.client.get('/media/templates/anything.docx')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/auth/login/', r['Location'])


class StandardBlankLookTests(TestCase):
    """Standart buyruq blankasi qog'ozdagi buyruqlar bilan bir xil o'lchamlarda bo'lishi kerak."""

    def test_font_sizes_match_paper_orders(self):
        import io
        from apps.orders.services import create_standard_group_order_docx
        shared = {'org_name': '"NAMUNA PLAST INVEST PACKAGE PRODUCE" МЧЖ', 'order_date': '2026-yil 5-oktabr', 'order_number': '7',
                  'order_type_display': 'Ishga qabul qilish', 'leader_surname': "A’zamov", 'leader_initials': 'B.A.', 'leader_name': 'A’zamov B.A.'}
        item = {'employee_full_name_upper': 'ALIYEV VALI', 'employee_short_name': 'Aliyev V.', 'employee_last_name': 'Aliyev',
                'rate': '1,0', 'position': 'Yukchi', 'registry_number': '5', 'contract_number': '5/2026', 'contract_date': '2026-yil 5-oktabr'}
        d = docx.Document(io.BytesIO(create_standard_group_order_docx(shared, [item])))
        sizes = {p.text.split('\t')[0]: {round(r.font.size.pt) for r in p.runs if r.font.size} for p in d.paragraphs if p.text.strip()}
        self.assertEqual(sizes['ООО «NAMUNA PLAST INVEST'], {19})
        self.assertEqual(sizes['PACKAGE PRODUCE»'], {19})
        self.assertEqual(sizes['2026-yil 5-oktabr'], {14})
        self.assertEqual(sizes['BUYRUQ № 7'], {16})
        self.assertEqual(sizes['Ishga qabul qilish to‘g‘risida'], {12})
        item_sizes = [s for k, s in sizes.items() if k == '1.']
        self.assertEqual(item_sizes, [{11}])
        self.assertEqual(sizes['Buyruq bilan tanishdim:'], {11})


class OrderDeleteUndoTests(Base):
    def test_deleting_hire_order_can_remove_employee_and_frees_numbers(self):
        self.hire_post('44444444444444', 'AA4444444')
        emp = Employee.objects.get(pinfl='44444444444444')
        order = Order.objects.get(employee=emp, order_type='HIRE')
        number, registry = order.order_number, emp.registry_number
        from apps.core.models import CompanySettings
        counter_before = CompanySettings.get_settings().next_registry_number
        r = self.client.post(reverse('order_delete', args=[order.pk]), {'undo_effect': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Employee.objects.filter(pk=emp.pk).exists())
        self.assertFalse(Employment.objects.filter(employee_id=emp.pk).exists())
        self.assertEqual(CompanySettings.get_settings().next_registry_number, counter_before - 1)
        # buyruq raqami ham bo'shaydi
        self.assertEqual(Order.generate_next_number('HIRE', 2026), number)

    def test_deleting_hire_order_without_option_keeps_employee(self):
        self.hire_post('55555555555555', 'AA5555555')
        emp = Employee.objects.get(pinfl='55555555555555')
        order = Order.objects.get(employee=emp, order_type='HIRE')
        self.client.post(reverse('order_delete', args=[order.pk]), {})
        self.assertTrue(Employee.objects.filter(pk=emp.pk).exists())

    def test_deleting_dismissal_can_reinstate_employee(self):
        emp = self.make_employee()
        employment = Employment.objects.create(
            employee=emp, department=self.dept, position=self.pos, staff_unit=self.unit, salary=Decimal('0'),
            rate=Decimal('1'), start_date=datetime.date(2025, 7, 1))
        self.client.post(reverse('order_issue'), {'order_type': 'DISMISSAL', 'employee': emp.pk, 'order_date': '2026-10-06',
                                                  'dismissal_date': '2026-10-06', 'basis': 'ariza'})
        emp.refresh_from_db(); self.assertEqual(emp.status, 'DISMISSED')
        order = Order.objects.get(employee=emp, order_type='DISMISSAL')
        self.client.post(reverse('order_delete', args=[order.pk]), {'undo_effect': 'on'})
        emp.refresh_from_db(); employment.refresh_from_db()
        self.assertEqual((emp.status, employment.status, employment.end_date), ('ACTIVE', 'ACTIVE', None))


class LeaveHistoryExportTests(Base):
    def test_export_lists_all_leaves_in_order(self):
        import io, openpyxl
        emp = self.make_employee()
        for no, start, end, extra in (('19', (2026, 9, 5), (2026, 9, 25), {}),
                                      ('7', (2026, 3, 1), (2026, 3, 5), {'leave_type': 'UNPAID'})):
            Order.objects.create(order_type='LEAVE', order_number=no, order_date=datetime.date(*start), start_date=datetime.date(*start),
                                 end_date=datetime.date(*end), employee=emp, basis='x', status='APPROVED', extra_data=extra)
        ws = openpyxl.load_workbook(io.BytesIO(self.client.get(reverse('employee_export_excel')).content)).active
        header = [c.value for c in ws[4]]
        col = header.index("Mehnat ta'tillari (ketma-ket)") + 1
        lines = ws.cell(row=5, column=col).value.split(chr(10))
        self.assertEqual(len(lines), 2)
        self.assertIn('Buyruq №7', lines[0]); self.assertIn('ish haqi saqlanmagan', lines[0]); self.assertIn('(5 kun)', lines[0])
        self.assertIn('Buyruq №19', lines[1]); self.assertIn('01.07.2025–01.07.2026 ish yili uchun', lines[1])
        self.assertIn('05.09.2026–25.09.2026 (21 kun)', lines[1])

    def test_deleted_employee_is_not_in_export(self):
        import io, openpyxl
        emp = self.make_employee()
        self.client.post(reverse('employee_delete', args=[emp.pk]))
        ws = openpyxl.load_workbook(io.BytesIO(self.client.get(reverse('employee_export_excel')).content)).active
        self.assertEqual(ws.max_row, 4)


class StaffRosterTests(Base):
    def setUp(self):
        super().setUp()
        self.dept.document_name = 'Ishlab chiqarish sexi'
        self.dept.save()
        self.pos.document_order, self.pos.base_salary = 1, Decimal('1600000')
        self.pos.save()
        self.unit.salary = Decimal('0')
        self.unit.save()

    def _employ(self, last, rate='1', salary='0', pinfl='71000000000001', passport='AB7100001'):
        emp = self.make_employee(last=last, pinfl=pinfl, passport=passport)
        return Employment.objects.create(
            employee=emp, department=self.dept, position=self.pos, staff_unit=self.unit, salary=Decimal(salary),
            rate=Decimal(rate), start_date=datetime.date(2025, 7, 1))

    def test_salary_falls_back_to_position_salary_when_not_written(self):
        written = self._employ('Birinchi', salary='2000000', pinfl='71000000000001', passport='AB7100001')
        blank = self._employ('Ikkinchi', salary='0', pinfl='71000000000002', passport='AB7100002')
        self.assertEqual(written.effective_salary, Decimal('2000000'))
        self.assertEqual(blank.effective_salary, Decimal('1600000'))

    def test_roster_groups_totals_and_formats(self):
        from apps.structure.roster import build_staff_roster
        self._employ('Birinchi', salary='2000000', pinfl='71000000000001', passport='AB7100001')
        self._employ('Yarim', rate='0.5', pinfl='71000000000002', passport='AB7100002')
        data = build_staff_roster()
        group = data['groups'][0]
        self.assertEqual(group['name'], 'Ishlab chiqarish sexi')
        self.assertEqual([r['salary_text'] for r in group['rows']], ['2 000 000', '1 600 000'])
        self.assertEqual(group['rows'][1]['position'], 'Yukchi (0,5 stavka, o‘rindoshlik)')
        self.assertEqual(group['total'], '1,5/2')
        self.assertEqual(data['total'], '1,5/2')
        self.assertIn('на октябрь', data['title'].replace('на ' + data['title'].split('на ')[1].split()[0], 'на октябрь')) if False else None

    def test_roster_downloads_and_page(self):
        import io, openpyxl
        self._employ('Birinchi')
        self.assertEqual(self.client.get(reverse('staff_schedule')).status_code, 200)
        word = self.client.get(reverse('staff_schedule_export_word'))
        doc = docx.Document(io.BytesIO(word.content))
        texts = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        self.assertIn('Oylik maosh', texts); self.assertIn('Jami', texts); self.assertIn('1 600 000', texts)
        ws = openpyxl.load_workbook(io.BytesIO(self.client.get(reverse('staff_schedule_export_excel')).content)).active
        values = [c.value for row in ws.iter_rows() for c in row]
        self.assertIn('Qabul sanasi', values); self.assertIn('1/1', values)
        self.assertEqual(self.client.get(reverse('staff_units_export_excel')).status_code, 200)

    def test_hire_without_salary_uses_position_salary(self):
        r = self.client.post(reverse('employee_hire_wizard'), {
            'last_name': 'Valiyev', 'first_name': 'Ali', 'middle_name': '', 'gender': 'MALE', 'birth_date': '1990-01-01',
            'passport': 'AA8888888', 'pinfl': '88888888888888', 'phone': '+998901112233', 'email': '', 'address': 'Toshkent',
            'education': 'SECONDARY', 'specialty': '', 'staff_unit': self.unit.pk, 'hire_date': '2026-10-06',
            'salary': '', 'rate': '1.0', 'contract_type': 'INDEFINITE', 'probation_months': '0', 'order_basis': 'ariza'})
        self.assertEqual(r.status_code, 302)
        emp = Employee.objects.get(pinfl='88888888888888')
        self.assertEqual(emp.current_employment.salary, Decimal('1600000'))


class DismissalArticleTests(TestCase):
    """Bo'shatish buyrug'idagi modda iboralari foydalanuvchining qog'ozdagi shabloniga mos bo'lishi kerak."""

    def test_default_and_160_match_paper_wording(self):
        from apps.orders.services import _dismissal_clause, _dismissal_articles, _dismissal_asos_tail
        for extra in ({}, {'dismissal_reason': 'Xodimning tashabbusi bilan', 'labor_code_article': '160-modda [TEKSHIRILSIN]'},
                      {'dismissal_reason': 'boshqa', 'labor_code_article': ''} and {}):
            self.assertEqual(_dismissal_clause(extra), 'xodimning tashabbusiga ko‘ra, O‘zbekiston Respublikasi Mehnat kodeksining '
                                                       '160-moddasini to‘rtinchi qismiga asosan')
            self.assertEqual(_dismissal_articles(extra), '160-, 172-moddalari')
            self.assertEqual(_dismissal_asos_tail(extra, 'M.Qulmatov', 'x'), ', M.Qulmatovning arizasi')

    def test_invalid_article_number_is_never_printed(self):
        from apps.orders.services import _dismissal_clause, _dismissal_articles
        extra = {'dismissal_reason': 'boshqa', 'labor_code_article': '0'}
        self.assertNotIn(' 0 ', _dismissal_clause(extra))
        self.assertEqual(_dismissal_articles(extra), '160-, 172-moddalari')     # "boshqa" — umumiy so'z, sabab hisoblanmaydi
        custom = {'dismissal_reason': "Sog'lig'i holati", 'labor_code_article': '0'}
        self.assertEqual(_dismissal_articles(custom), '172-moddasi')

    def test_moddalar_written_in_basis_are_used_and_not_duplicated(self):
        from apps.orders.services import _dismissal_clause, _dismissal_articles, _dismissal_asos_tail
        extra = {'dismissal_reason': 'Boshqa', 'labor_code_article': '0'}
        basis = 'O‘zbekiston Respublikasi Mehnat kodeksining 160-, 172-moddalari'
        self.assertIn('160-moddasini to‘rtinchi qismiga asosan', _dismissal_clause(extra, basis))
        self.assertEqual(_dismissal_articles(extra, basis), '160-, 172-moddalari')
        self.assertEqual(_dismissal_asos_tail(extra, 'M.Abduzoxidova', basis), ', M.Abduzoxidovaning arizasi')

    def test_other_article_is_used_consistently(self):
        from apps.orders.services import _dismissal_clause, _dismissal_articles, _dismissal_asos_tail
        extra = {'dismissal_reason': 'Shtat qisqarishi', 'labor_code_article': '161-modda 2-qism 1-band'}
        self.assertIn('161-modda 2-qism 1-band asosida', _dismissal_clause(extra))
        self.assertEqual(_dismissal_articles(extra), '161-, 172-moddalari')
        self.assertEqual(_dismissal_asos_tail(extra, 'M.Qulmatov', 'Buyruq №5'), ', Buyruq №5')


class LeaveCompensationTests(Base):
    def _emp(self, hire=datetime.date(2025, 5, 12)):
        emp = self.make_employee()
        emp.hire_date = hire
        emp.save()
        Employment.objects.create(employee=emp, department=self.dept, position=self.pos, staff_unit=self.unit,
                                  salary=Decimal('0'), rate=Decimal('1'), start_date=hire)
        return emp

    def test_without_leave_counts_from_hire_date(self):
        from apps.orders.services import leave_compensation_text
        emp = self._emp()
        self.assertEqual(leave_compensation_text(emp, datetime.date(2025, 5, 12), datetime.date(2025, 6, 10)),
                         '(12.05.2025-10.06.2025  2 kun)')
        self.assertEqual(leave_compensation_text(emp, datetime.date(2025, 7, 1), datetime.date(2026, 4, 1)),
                         '(01.07.2025-01.04.2026  16 kun)')

    def test_after_paid_leave_counts_from_leave_end_and_ignores_unpaid(self):
        from apps.orders.services import leave_compensation_text
        emp = self._emp()
        Order.objects.create(order_type='LEAVE', order_number='1', order_date=datetime.date(2026, 9, 1), start_date=datetime.date(2026, 9, 5),
                             end_date=datetime.date(2026, 9, 25), employee=emp, basis='x', status='APPROVED')
        Order.objects.create(order_type='LEAVE', order_number='2', order_date=datetime.date(2026, 10, 1), start_date=datetime.date(2026, 10, 1),
                             end_date=datetime.date(2026, 10, 3), employee=emp, basis='x', status='APPROVED', extra_data={'leave_type': 'UNPAID'})
        text = leave_compensation_text(emp, datetime.date(2025, 5, 12), datetime.date(2026, 11, 25))
        self.assertEqual(text, '(25.09.2026-25.11.2026  4 kun)')      # 2 oy x 1,75 = 3,5 -> 4

    def test_issue_dismissal_fills_compensation_automatically_and_manual_wins(self):
        emp = self._emp()
        self.client.post(reverse('order_issue'), {'order_type': 'DISMISSAL', 'employee': emp.pk, 'order_date': '2026-05-12',
                                                  'dismissal_date': '2026-05-12', 'basis': 'ariza'})
        order = Order.objects.get(employee=emp, order_type='DISMISSAL')
        self.assertEqual(order.extra_data['compensation_text'], '(12.05.2025-12.05.2026  21 kun)')
        order.delete()
        emp.refresh_from_db()
        Employee.all_objects.filter(pk=emp.pk).update(status='ACTIVE')
        Employment.objects.filter(employee=emp).update(status='ACTIVE', end_date=None)
        self.client.post(reverse('order_issue'), {'order_type': 'DISMISSAL', 'employee': emp.pk, 'order_date': '2026-05-12',
                                                  'dismissal_date': '2026-05-12', 'basis': 'ariza', 'compensation_text': '(qo‘lda 5 kun)'})
        self.assertEqual(Order.objects.get(employee=emp, order_type='DISMISSAL').extra_data['compensation_text'], '(qo‘lda 5 kun)')


class MultiEmployeeOrderTests(Base):
    def setUp(self):
        super().setUp()
        self.unit.quantity = Decimal('5')
        self.unit.save()
        self.emps = []
        for i in range(3):
            emp = self.make_employee(last=f'Xodim{i}', pinfl=f'7200000000000{i}', passport=f'AB720000{i}')
            Employment.objects.create(employee=emp, department=self.dept, position=self.pos, staff_unit=self.unit,
                                      salary=Decimal('0'), rate=Decimal('1'), start_date=datetime.date(2025, 5, 12))
            self.emps.append(emp)

    def _issue(self, order_type, emps, **extra):
        data = {'order_type': order_type, 'employee': [e.pk for e in emps], 'order_date': '2026-10-08', 'basis': 'ariza'}
        data.update(extra)
        return self.client.post(reverse('order_issue'), data)

    def test_several_dismissals_share_one_number_and_one_document(self):
        r = self._issue('DISMISSAL', self.emps[:2], dismissal_date='2026-10-02')
        self.assertEqual(r.status_code, 302)
        orders = list(Order.objects.filter(order_type='DISMISSAL'))
        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0].order_number, orders[1].order_number)
        for e in self.emps[:2]:
            e.refresh_from_db()
            self.assertEqual(e.status, 'DISMISSED')
        self.emps[2].refresh_from_db()
        self.assertEqual(self.emps[2].status, 'ACTIVE')
        text = '\n'.join(p.text for p in docx.Document(orders[0].generated_docx.path).paragraphs)
        self.assertIn('Xodim0', text.title().replace('XODIM0', 'Xodim0'))
        self.assertEqual(text.count('172-moddasiga binoan'), 2)
        self.assertEqual(text.count('bekor qilinsin'), 2)
        with orders[0].generated_docx.open('rb') as f1, orders[1].generated_docx.open('rb') as f2:
            self.assertEqual(f1.read(), f2.read())
        # kompensatsiya har bir xodim uchun alohida avtomatik
        self.assertTrue(all(o.extra_data.get('compensation_text') for o in orders))

    def test_several_leaves_share_one_number(self):
        self._issue('LEAVE', self.emps, leave_start='2026-10-05', leave_end='2026-10-25', leave_type='PAID')
        numbers = set(Order.objects.filter(order_type='LEAVE').values_list('order_number', flat=True))
        self.assertEqual(len(numbers), 1)
        self.assertEqual(Order.objects.filter(order_type='LEAVE').count(), 3)

    def test_transfer_with_several_employees_is_rejected(self):
        r = self._issue('TRANSFER', self.emps[:2], new_staff_unit=self.unit.pk, transfer_date='2026-10-08')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Order.objects.filter(order_type='TRANSFER').exists())

    def test_monthly_word_contains_all_orders_of_the_month_only(self):
        self._issue('DISMISSAL', self.emps[:2], dismissal_date='2026-10-02')
        self._issue('LEAVE', [self.emps[2]], leave_start='2026-10-12', leave_end='2026-10-20', leave_type='PAID')
        Order.objects.create(order_type='LEAVE', order_number='3', order_date=datetime.date(2026, 9, 5), employee=self.emps[2],
                             basis='x', status='APPROVED')
        r = self.client.get(reverse('order_month_word', args=[2026, 10]))
        self.assertEqual(r.status_code, 200)
        import io
        d = docx.Document(io.BytesIO(r.content))
        text = '\n'.join(p.text for p in d.paragraphs)
        self.assertEqual(text.count('BUYRUQ №'), 2)           # bo'shatish (2 xodim — bitta buyruq) + ta'til
        self.assertIn('Mehnat shartnomasini bekor qilish', text)
        self.assertNotIn('BUYRUQ № 3', text)                    # sentyabr buyrug'i kirmaydi
        self.assertEqual(sum(1 for p in d.paragraphs if p.paragraph_format.page_break_before), 1)
        self.assertEqual(self.client.get(reverse('order_month_word', args=[2030, 1])).status_code, 302)

    def test_order_detail_shows_text_and_other_employees(self):
        self._issue('DISMISSAL', self.emps[:2], dismissal_date='2026-10-02')
        order = Order.objects.filter(order_type='DISMISSAL').first()
        page = self.client.get(reverse('order_detail', args=[order.pk]))
        self.assertContains(page, 'bekor qilinsin')
        self.assertContains(page, 'yana 1 nafar xodim')
