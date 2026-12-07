"""Prikaz namunalaridan olingan shablonlar uchun buyruq konteksti (ta'til ish yili, bo'shatish sanasi, kompensatsiya)."""

import datetime
from decimal import Decimal
from django.test import TestCase
from apps.employees.models import Employee
from apps.orders.models import Order
from apps.orders.services import get_order_context


class PrikazContextTestCase(TestCase):
    def setUp(self):
        self.emp = Employee.objects.create(
            first_name='Farida', last_name='Gafurova', birth_date=datetime.date(1984, 6, 1),
            passport_series_number='AD7152554', pinfl='40106840261699', address_residential='x',
            phone='x', hire_date=datetime.date(2025, 7, 1))

    def test_leave_context_computes_work_year_days_and_return_date(self):
        order = Order.objects.create(
            order_type='LEAVE', order_number='16', order_date=datetime.date(2026, 6, 8),
            start_date=datetime.date(2026, 6, 8), end_date=datetime.date(2026, 6, 28),
            employee=self.emp, basis='x', status='APPROVED')
        ctx = get_order_context(order)
        self.assertEqual(ctx['leave_work_year'], '2025-yil 01-iyuldan 2026-yil 01-iyulgacha')
        self.assertEqual(ctx['leave_days'], '21')
        self.assertEqual(ctx['return_date'], '2026-yil 29-iyun')
        self.assertEqual(ctx['employee_initial_surname'], 'F.Gafurova')

    def test_dismissal_context_has_date_and_compensation(self):
        order = Order.objects.create(
            order_type='DISMISSAL', order_number='4', order_date=datetime.date(2026, 4, 24),
            end_date=datetime.date(2026, 4, 24), employee=self.emp, basis='x', status='APPROVED',
            extra_data={'compensation_text': '(01.07.2025-01.04.2026  16 kun)'})
        ctx = get_order_context(order)
        self.assertEqual(ctx['dismissal_date'], '2026-yil 24-aprel')
        self.assertEqual(ctx['compensation_text'], '(01.07.2025-01.04.2026  16 kun)')

    def test_employee_without_birth_date_can_exist(self):
        """Tarixiy import qilingan xodimda tug'ilgan sana noma'lum bo'lishi mumkin — yosh None qaytadi."""
        e = Employee(first_name='A', last_name='B', hire_date=datetime.date(2025, 5, 12),
                     address_residential='x', phone='x', tabel_number='TAB-9999')
        super(Employee, e).save()
        self.assertIsNone(Employee.objects.get(pk=e.pk).age)


class ContractRateTextTestCase(TestCase):
    """Mehnat shartnomasi shablonidagi {{ rate_text }} — faqat o'rindoshlik (to'liq bo'lmagan stavka) uchun to'ladi."""

    def _contract(self, rate, ctype):
        from apps.structure.models import Department, Position, StaffUnit
        from apps.employees.models import Employment
        from apps.orders.models import Contract
        emp = Employee.objects.create(
            first_name='Ali', last_name='Valiyev', birth_date=datetime.date(1990, 1, 1),
            passport_series_number='AA1234567', pinfl='12345678901234', address_residential='x',
            phone='x', hire_date=datetime.date(2025, 7, 1))
        dept = Department.objects.create(name='Sex', short_name='S')
        pos = Position.objects.create(department=dept, title='Hamshira')
        unit = StaffUnit.objects.create(department=dept, position=pos, quantity=Decimal('1'), salary=Decimal('0'))
        employment = Employment.objects.create(
            employee=emp, department=dept, position=pos, staff_unit=unit, salary=Decimal('0'), rate=rate,
            start_date=datetime.date(2025, 7, 1), contract_type=ctype)
        return Contract.objects.create(
            contract_number='34/2025', contract_date=datetime.date(2025, 7, 1), employee=emp, employment=employment,
            contract_type='INDEFINITE', salary=Decimal('0'), working_hours='сменалик', vacation_days=21)

    def _rate_text_in_docx(self, contract):
        import docx, tempfile
        from django.test import override_settings
        from apps.orders.services import generate_contract_docx
        from django.core.cache import cache
        from apps.core.models import CompanySettings
        _cs = CompanySettings.get_settings()
        _cs.document_script = 'CYRILLIC'      # shartnoma matni kirillda tekshiriladi
        _cs.save()
        cache.clear()
        self.addCleanup(cache.clear)
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            generate_contract_docx(contract)
            contract.refresh_from_db()
            d = docx.Document(contract.generated_docx.path)
            return '\n'.join(p.text for p in d.paragraphs)

    def test_part_time_contract_mentions_half_rate(self):
        text = self._rate_text_in_docx(self._contract(Decimal('0.50'), 'PART_TIME'))
        self.assertIn('0,5 ставка ўриндошлик', text)

    def test_full_time_contract_has_no_part_time_wording(self):
        text = self._rate_text_in_docx(self._contract(Decimal('1.00'), 'INDEFINITE'))
        self.assertNotIn('ўриндошлик', text)
