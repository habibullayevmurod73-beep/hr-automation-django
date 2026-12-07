"""Ishga qabul qilish yagona oynasi (Wizard) va hujjatlar avto-generatsiyasi testi."""

from decimal import Decimal
import datetime
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import User
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import Employee, Employment
from apps.orders.models import Order, Contract, JobDescription


class HireWizardTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='admin_test',
            password='TestPassword123!',
            role='ADMIN'
        )
        self.client = Client()
        self.client.login(username='admin_test', password='TestPassword123!')

        self.dept = Department.objects.create(name="Savdo bo'limi", short_name="Savdo")
        self.pos = Position.objects.create(department=self.dept, title="Savdo menejeri")
        self.staff_unit = StaffUnit.objects.create(
            department=self.dept,
            position=self.pos,
            quantity=Decimal('2.0'),
            salary=Decimal('7000000')
        )

    def test_hire_wizard_full_flow(self):
        """Yagona oyna orqali xodim qabul qilinganda 4 ta hujjat va shtat avtomatik yangilanishi testi."""
        data = {
            'last_name': 'Sobirov',
            'first_name': 'Otabek',
            'middle_name': 'Ulug\'bekovich',
            'gender': 'MALE',
            'birth_date': '1993-07-14',
            'passport': 'AC9876543',
            'pinfl': '31407931234567',
            'phone': '+998901234567',
            'email': 'otabek@example.uz',
            'address': 'Toshkent sh., Yunusobod 14-mavze',
            'education': 'BACHELOR',
            'specialty': 'Marketing va savdo',
            'staff_unit': self.staff_unit.pk,
            'hire_date': '2026-09-21',
            'salary': '7000000',
            'rate': '1.0',
            'contract_type': 'INDEFINITE',
            'probation_months': '2',
            'order_basis': 'Xodim arizasi va mehnat shartnomasi',
        }

        response = self.client.post(reverse('employee_hire_wizard'), data)
        self.assertEqual(response.status_code, 302)

        # 1. Xodim yaratildimi?
        emp = Employee.objects.filter(pinfl='31407931234567').first()
        self.assertIsNotNone(emp)
        self.assertEqual(emp.full_name, "Sobirov Otabek Ulug'bekovich")
        self.assertEqual(emp.status, 'ACTIVE')
        self.assertTrue(emp.tabel_number.startswith('TAB-'))
        self.assertIsNotNone(emp.registry_number)

        # 2. Shtat band qilindimi?
        self.staff_unit.refresh_from_db()
        self.assertEqual(self.staff_unit.filled_quantity, Decimal('1.0'))
        self.assertEqual(self.staff_unit.vacant_quantity, Decimal('1.0'))

        # 3. Buyruq yaratildimi va Word bormi?
        hire_order = Order.objects.filter(employee=emp, order_type='HIRE').first()
        self.assertIsNotNone(hire_order)
        self.assertEqual(hire_order.status, 'APPROVED')
        self.assertTrue(bool(hire_order.generated_docx))

        # 4. Mehnat shartnomasi yaratildimi va Word bormi?
        contract = Contract.objects.filter(employee=emp).first()
        self.assertIsNotNone(contract)
        self.assertEqual(contract.salary, Decimal('7000000'))
        self.assertTrue(bool(contract.generated_docx))

        # 5. Lavozim yo'riqnomasi yaratildimi va Word bormi?
        job_desc = JobDescription.objects.filter(employee=emp).first()
        self.assertIsNotNone(job_desc)
        self.assertTrue(bool(job_desc.generated_docx))


class GroupHireWizardTestCase(TestCase):
    """Guruh holda (bitta buyruq raqami ostida bir nechta xodim) ishga qabul qilish testi."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='admin_group_test',
            password='TestPassword123!',
            role='ADMIN'
        )
        self.client = Client()
        self.client.login(username='admin_group_test', password='TestPassword123!')

        self.dept = Department.objects.create(name="Ishlab chiqarish", short_name="IC")
        self.pos1 = Position.objects.create(department=self.dept, title="Kassir")
        self.pos2 = Position.objects.create(department=self.dept, title="Qadoqlovchi")
        self.unit1 = StaffUnit.objects.create(department=self.dept, position=self.pos1, quantity=Decimal('1.0'), salary=Decimal('4000000'))
        self.unit2 = StaffUnit.objects.create(department=self.dept, position=self.pos2, quantity=Decimal('1.0'), salary=Decimal('3500000'))

    def _employee_row(self, idx, last_name, first_name, pinfl, passport, staff_unit):
        return {
            f'last_name_{idx}': last_name,
            f'first_name_{idx}': first_name,
            f'middle_name_{idx}': "",
            f'gender_{idx}': 'MALE',
            f'birth_date_{idx}': '1995-01-01',
            f'passport_{idx}': passport,
            f'pinfl_{idx}': pinfl,
            f'phone_{idx}': '+998901112233',
            f'email_{idx}': '',
            f'address_{idx}': "Toshkent sh.",
            f'education_{idx}': 'BACHELOR',
            f'specialty_{idx}': '',
            f'staff_unit_{idx}': staff_unit.pk,
            f'salary_{idx}': str(staff_unit.salary),
            f'rate_{idx}': '1.0',
            f'probation_months_{idx}': '0',
        }

    def test_group_hire_wizard_page_loads(self):
        """Guruh wizard sahifasi (GET) xatosiz ochilishi kerak (shablon render xatosiga qarshi)."""
        response = self.client.get(reverse('employee_group_hire_wizard'))
        self.assertEqual(response.status_code, 200)

    def test_group_hire_creates_orders_with_shared_number(self):
        """2 nafar xodim guruh holda yuborilganda bitta umumiy Buyruq raqami bilan
        ikkita Order yaratilishi va bitta birlashtirilgan .docx ikkalasiga ham
        saqlanishini tekshiradi."""
        data = {
            'hire_date': '2026-09-23',
            'contract_type': 'INDEFINITE',
            'order_basis': "Xodimlarning arizalari va mehnat shartnomalari",
        }
        data.update(self._employee_row(1, 'Omonov', 'Anvar', '10101011111111', 'AA1111111', self.unit1))
        data.update(self._employee_row(2, 'Saydaliyeva', 'Ziyoda', '20202022222222', 'AA2222222', self.unit2))

        response = self.client.post(reverse('employee_group_hire_wizard'), data)
        self.assertEqual(response.status_code, 302)

        emp1 = Employee.objects.get(pinfl='10101011111111')
        emp2 = Employee.objects.get(pinfl='20202022222222')
        self.assertIsNotNone(emp1.registry_number)
        self.assertIsNotNone(emp2.registry_number)
        self.assertNotEqual(emp1.registry_number, emp2.registry_number)

        order1 = Order.objects.get(employee=emp1, order_type='HIRE')
        order2 = Order.objects.get(employee=emp2, order_type='HIRE')

        self.assertEqual(order1.order_number, order2.order_number)
        self.assertTrue(bool(order1.generated_docx))
        self.assertTrue(bool(order2.generated_docx))

        with order1.generated_docx.open('rb') as f1, order2.generated_docx.open('rb') as f2:
            self.assertEqual(f1.read(), f2.read())

        self.assertTrue(Contract.objects.filter(employee=emp1).exists())
        self.assertTrue(Contract.objects.filter(employee=emp2).exists())

    def test_group_hire_requires_at_least_two_employees(self):
        """Faqat 1 ta xodim bilan guruh formasi yuborilsa, xato ko'rsatilib qayta yo'naltirilishi kerak."""
        data = {
            'hire_date': '2026-09-23',
            'contract_type': 'INDEFINITE',
            'order_basis': "Xodimlarning arizalari",
        }
        data.update(self._employee_row(1, 'Omonov', 'Anvar', '30303033333333', 'AA3333333', self.unit1))

        response = self.client.post(reverse('employee_group_hire_wizard'), data)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Employee.objects.filter(pinfl='30303033333333').exists())


class WorkingFilterIncludesOnLeaveTestCase(TestCase):
    def test_default_list_and_export_include_on_leave_employees(self):
        import io, openpyxl
        User.objects.create_user(username='wf_admin', password='TestPassword123!', role='ADMIN')
        c = Client(); c.login(username='wf_admin', password='TestPassword123!')
        for i, st in enumerate(['ACTIVE', 'ON_LEAVE', 'DISMISSED']):
            Employee.objects.create(
                first_name=f'Ism{i}', last_name=f'Fam{i}', birth_date=datetime.date(1990, 1, 1),
                passport_series_number=f'AA123456{i}', pinfl=f'1234567890123{i}', address_residential='x',
                phone='x', hire_date=datetime.date(2026, 1, 1), status=st)
        response = c.get(reverse('employee_list'))
        self.assertContains(response, 'Fam0'); self.assertContains(response, 'Fam1')
        self.assertNotContains(response, 'Fam2')
        ws = openpyxl.load_workbook(io.BytesIO(c.get(reverse('employee_export_excel')).content)).active
        names = [ws.cell(row=r, column=2).value for r in range(5, ws.max_row + 1)]
        self.assertEqual(len(names), 2)
