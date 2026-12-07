"""Yangi buyruq chiqarish (ishdan bo'shatish, ta'til, o'tkazish, maosh o'zgartirish) testlari."""

import datetime
from decimal import Decimal
import docx
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import Employee, Employment, DismissalReason
from apps.orders.models import Order


class OrderIssueTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='issue_test', password='TestPass123!', role='ADMIN')
        self.client = Client()
        self.client.login(username='issue_test', password='TestPass123!')

        self.dept = Department.objects.create(name="Ishlab chiqarish")
        self.pos = Position.objects.create(department=self.dept, title="Operator")
        self.pos2 = Position.objects.create(department=self.dept, title="Katta operator")
        self.unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('2.0'), salary=Decimal('4000000'))
        self.unit2 = StaffUnit.objects.create(department=self.dept, position=self.pos2, quantity=Decimal('1.0'), salary=Decimal('6000000'))

        self.emp = Employee.objects.create(
            first_name="Sardor", last_name="Tojiyev",
            birth_date=datetime.date(1992, 3, 3),
            passport_series_number="AA1112223",
            pinfl="11122233344455",
            address_residential="Toshkent",
            phone="+998901112233",
            hire_date=datetime.date(2026, 1, 1),
            status=Employee.Status.ACTIVE,
        )
        self.employment = Employment.objects.create(
            employee=self.emp, department=self.dept, position=self.pos, staff_unit=self.unit,
            start_date=datetime.date(2026, 1, 1), salary=Decimal('4000000'), rate=Decimal('1.0'),
            status=Employment.Status.ACTIVE,
        )

    def test_issue_dismissal_order(self):
        reason = DismissalReason.objects.create(name="O'z arizasiga ko'ra", labor_code_article="Modda 174")
        response = self.client.post(reverse('order_issue'), {
            'order_type': 'DISMISSAL',
            'employee': self.emp.pk,
            'order_date': '2026-06-01',
            'basis': "Xodimning arizasi",
            'dismissal_date': '2026-06-05',
            'dismissal_reason': reason.pk,
        })
        self.assertEqual(response.status_code, 302)

        self.emp.refresh_from_db()
        self.employment.refresh_from_db()
        self.assertEqual(self.emp.status, 'DISMISSED')
        self.assertEqual(self.emp.dismissal_date, datetime.date(2026, 6, 5))
        self.assertEqual(self.employment.status, 'TERMINATED')

        order = Order.objects.get(employee=self.emp, order_type='DISMISSAL')
        self.assertTrue(bool(order.generated_docx))
        doc = docx.Document(order.generated_docx.path)
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn("bekor qilinsin", text)
        self.assertIn("operator", text.lower())

    def test_issue_leave_order_unpaid(self):
        today = timezone.now().date()
        start = today - datetime.timedelta(days=2)
        end = today + datetime.timedelta(days=10)
        response = self.client.post(reverse('order_issue'), {
            'order_type': 'LEAVE',
            'employee': self.emp.pk,
            'order_date': today.strftime('%Y-%m-%d'),
            'basis': "Xodimning arizasi",
            'leave_start': start.strftime('%Y-%m-%d'),
            'leave_end': end.strftime('%Y-%m-%d'),
            'leave_type': 'UNPAID',
        })
        self.assertEqual(response.status_code, 302)

        self.emp.refresh_from_db()
        self.assertEqual(self.emp.status, 'ON_LEAVE')
        self.assertIn("Mehnat ta'tilida", self.emp.status_detail_display)

        order = Order.objects.get(employee=self.emp, order_type='LEAVE')
        self.assertEqual(order.start_date, start)
        self.assertEqual(order.end_date, end)
        doc = docx.Document(order.generated_docx.path)
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn("ish haqi saqlanmagan holda", text.lower())

    def test_issue_transfer_order(self):
        response = self.client.post(reverse('order_issue'), {
            'order_type': 'TRANSFER',
            'employee': self.emp.pk,
            'order_date': '2026-08-01',
            'basis': "Xodimning arizasi",
            'transfer_date': '2026-08-10',
            'new_staff_unit': self.unit2.pk,
        })
        self.assertEqual(response.status_code, 302)

        self.employment.refresh_from_db()
        self.assertEqual(self.employment.status, 'TERMINATED')

        new_employment = self.emp.employments.filter(status='ACTIVE').first()
        self.assertIsNotNone(new_employment)
        self.assertEqual(new_employment.position, self.pos2)
        self.assertEqual(new_employment.staff_unit, self.unit2)

        order = Order.objects.get(employee=self.emp, order_type='TRANSFER')
        doc = docx.Document(order.generated_docx.path)
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn("Katta operator", text)

    def test_issue_salary_change_order(self):
        response = self.client.post(reverse('order_issue'), {
            'order_type': 'SALARY_CHANGE',
            'employee': self.emp.pk,
            'order_date': '2026-09-01',
            'basis': "Bo'lim boshlig'i taqdimnomasi",
            'salary_change_date': '2026-09-05',
            'new_salary': '5500000',
        })
        self.assertEqual(response.status_code, 302)

        self.employment.refresh_from_db()
        self.assertEqual(self.employment.salary, Decimal('5500000'))

        order = Order.objects.get(employee=self.emp, order_type='SALARY_CHANGE')
        doc = docx.Document(order.generated_docx.path)
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn("oylik maoshi", text)

    def test_issue_order_page_loads(self):
        response = self.client.get(reverse('order_issue'))
        self.assertEqual(response.status_code, 200)


class OtherDismissalReasonTests(OrderIssueTestCase):
    def test_custom_reason_is_used_in_order_and_saved_to_list(self):
        from apps.employees.models import DismissalReason
        response = self.client.post(reverse('order_issue'), {
            'order_type': 'DISMISSAL', 'employee': self.emp.pk, 'order_date': '2026-10-08', 'dismissal_date': '2026-10-08',
            'basis': 'ariza', 'dismissal_reason': 'OTHER', 'other_reason_name': "Sog'lig'i holati bo'yicha",
            'other_reason_article': '161-modda 2-qism 5-band', 'other_reason_save': 'on'})
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get(employee=self.emp, order_type='DISMISSAL')
        self.assertEqual(order.extra_data['dismissal_reason'], "Sog'lig'i holati bo'yicha")
        text = '\n'.join(p.text for p in docx.Document(order.generated_docx.path).paragraphs)
        self.assertIn('161-modda 2-qism 5-band', text)
        self.assertTrue(DismissalReason.objects.filter(name="Sog'lig'i holati bo'yicha").exists())

    def test_custom_reason_requires_text(self):
        self.client.post(reverse('order_issue'), {
            'order_type': 'DISMISSAL', 'employee': self.emp.pk, 'order_date': '2026-10-08', 'basis': 'x',
            'dismissal_reason': 'OTHER', 'other_reason_name': ''})
        self.assertFalse(Order.objects.filter(order_type='DISMISSAL').exists())


class UnpaidLeaveOrderTests(OrderIssueTestCase):
    def test_unpaid_leave_option_matches_paper_template(self):
        r = self.client.post(reverse('order_issue'), {
            'order_type': 'LEAVE_UNPAID', 'employee': self.emp.pk, 'order_date': '2026-11-01',
            'leave_start': '2026-11-02', 'leave_end': '2026-11-30', 'basis': 'ariza'})
        self.assertEqual(r.status_code, 302)
        order = Order.objects.get(employee=self.emp, order_type='LEAVE')
        self.assertEqual(order.extra_data['leave_type'], 'UNPAID')
        text = '\n'.join(p.text for p in docx.Document(order.generated_docx.path).paragraphs)
        self.assertIn('Ish haqi saqlanmagan holda ta’til berish to‘g‘risida', text)
        self.assertIn('Mehnat kodeksining 241-moddasiga asosan 2026-yil 02-noyabr kunidan 2026-yil 30-noyabr kuniga qadar '
                      'ish haqi saqlanmagan holda ta’til berilsin.', text)
        self.assertIn('Xodimning ishga chiqish vaqti 2026-yil 01-dekabr kuni deb belgilansin.', text)
        self.assertIn('ASOS: O‘zbekiston Respublikasi Mehnat kodeksining 241-moddasi,', text)
        self.assertNotIn('217', text)
