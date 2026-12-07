"""Tashkilot sozlamalari (CompanySettings) yagona manba ekanligini va parol
validatsiyasini tekshiruvchi regression testlar."""

import io
import datetime
from decimal import Decimal
import docx
from PIL import Image
from django.test import TestCase, RequestFactory, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from apps.core.models import CompanySettings
from apps.core.context_processors import company_context
from apps.orders.services import create_standard_order_docx, get_order_context
from apps.orders.models import Order
from apps.employees.models import Employee
from apps.accounts.forms import UserCreateForm

User = get_user_model()


def _fake_png_bytes():
    img = Image.new('RGB', (40, 40), color='blue')
    out = io.BytesIO()
    img.save(out, format='PNG')
    return out.getvalue()


class CompanySettingsSingleSourceTestCase(TestCase):
    """CompanySettings o'zgartirilganda sayt va hujjatlar yangilanishini tekshiradi."""

    def setUp(self):
        cs = CompanySettings.get_settings()
        cs.org_name = 'Test MChJ "Yangi Nom"'
        cs.org_leader_title = "Bosh boshqaruvchi"
        cs.save()

    def test_context_processor_uses_company_settings(self):
        """Navbar/sarlavhalar uchun ishlatiladigan kontekst DB'dagi qiymatni qaytarishi kerak."""
        request = RequestFactory().get('/')
        ctx = company_context(request)
        self.assertEqual(ctx['ORG_NAME'], 'Test MChJ "Yangi Nom"')
        self.assertEqual(ctx['ORG_LEADER_TITLE'], "Bosh boshqaruvchi")

    def test_standard_order_docx_reflects_company_settings(self):
        """Shablon yuklanmagan holatdagi standart Buyruq blankasi CompanySettings'dagi nomni ko'rsatishi kerak."""
        order = Order.objects.create(
            order_type=Order.OrderType.HIRE,
            basis="Yozma ariza",
            status=Order.Status.APPROVED,
        )
        context = get_order_context(order)
        file_bytes = create_standard_order_docx(context)

        doc = docx.Document(io.BytesIO(file_bytes))
        full_text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn('Test MChJ "Yangi Nom"', full_text)
        self.assertNotIn("NAMUNA PLAST INVEST", full_text)


class UserCreateFormPasswordValidationTestCase(TestCase):
    """Admin yangi foydalanuvchi qo'shishda zaif parol rad etilishini tekshiradi."""

    def test_weak_password_rejected(self):
        form = UserCreateForm(data={
            'username': 'testuser1',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'test1@example.com',
            'phone': '',
            'role': 'HR',
            'department_name': '',
            'password': '123',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('password', form.errors)

    def test_strong_password_accepted(self):
        form = UserCreateForm(data={
            'username': 'testuser2',
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'test2@example.com',
            'phone': '',
            'role': 'HR',
            'department_name': '',
            'password': 'X7q!rT9zPled',
        })
        self.assertTrue(form.is_valid(), form.errors)


class CompanySettingsExtraFieldsTestCase(TestCase):
    """Sozlamalar sahifasiga qo'shilgan logotip, sinov muddati va o'rinbosar
    rahbar maydonlari to'g'ri saqlanishi va ishlatilishini tekshiradi."""

    def setUp(self):
        self.user = User.objects.create_user(username='settings_extra_test', password='TestPass123!', role='ADMIN')
        self.client = Client()
        self.client.login(username='settings_extra_test', password='TestPass123!')

    def _base_post_data(self, **overrides):
        cs = CompanySettings.get_settings()
        data = {
            'org_name': cs.org_name,
            'org_leader_title': cs.org_leader_title,
            'leader_full_name': cs.leader_full_name,
            'leader_short_name': cs.leader_short_name,
            'address': cs.address,
            'city': cs.city,
            'phone': cs.phone,
            'inn': cs.inn,
            'default_working_hours': cs.default_working_hours,
            'default_vacation_days': cs.default_vacation_days,
            'default_probation_months': cs.default_probation_months,
            'next_registry_number': cs.next_registry_number,
            'deputy_leader_title': '',
            'deputy_leader_full_name': '',
            'deputy_leader_short_name': '',
        }
        data.update(overrides)
        return data

    def test_save_deputy_leader_and_probation_months(self):
        response = self.client.post(reverse('settings'), self._base_post_data(
            default_probation_months='2',
            deputy_leader_title="Direktor o'rinbosari",
            deputy_leader_full_name="KARIMOV OLIM BAXTIYOROVICH",
            deputy_leader_short_name="Karimov O.B.",
        ))
        self.assertEqual(response.status_code, 302)

        cs = CompanySettings.get_settings()
        self.assertEqual(cs.default_probation_months, 2)
        self.assertEqual(cs.deputy_leader_title, "Direktor o'rinbosari")
        self.assertEqual(cs.deputy_leader_full_name, "KARIMOV OLIM BAXTIYOROVICH")

    def test_save_and_use_logo_in_generated_document(self):
        logo_file = SimpleUploadedFile('logo.png', _fake_png_bytes(), content_type='image/png')
        data = self._base_post_data()
        data['logo'] = logo_file
        response = self.client.post(reverse('settings'), data)
        self.assertEqual(response.status_code, 302)

        cs = CompanySettings.get_settings()
        self.assertTrue(bool(cs.logo))
        # Django test transaction'i DB o'zgarishini bekor qiladi, lekin fayl
        # tizimidagi haqiqiy faylni emas — shu sabab qo'lda tozalaymiz.
        self.addCleanup(cs.logo.delete, save=False)

        order = Order.objects.create(
            order_type=Order.OrderType.HIRE,
            basis="Ariza",
            status=Order.Status.APPROVED,
        )
        context = get_order_context(order)
        file_bytes = create_standard_order_docx(context)
        doc = docx.Document(io.BytesIO(file_bytes))
        self.assertTrue(len(doc.inline_shapes) > 0)

    def test_hire_wizard_uses_default_probation_months(self):
        cs = CompanySettings.get_settings()
        cs.default_probation_months = 6
        cs.save()

        response = self.client.get(reverse('employee_hire_wizard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="6"')


class NumberingStartTestCase(TestCase):
    """Buyruq, shartnoma va ro'yxat raqamlari boshlanishini Sozlamalardan boshqarish."""

    def setUp(self):
        User.objects.create_user(username='num_admin', password='TestPass123!', role='ADMIN')
        self.client = Client()
        self.client.login(username='num_admin', password='TestPass123!')
        self.year = datetime.date.today().year

    def _save(self, **extra):
        cs = CompanySettings.get_settings()
        data = {
            'org_name': cs.org_name, 'org_leader_title': cs.org_leader_title,
            'leader_full_name': cs.leader_full_name, 'leader_short_name': cs.leader_short_name,
            'address': cs.address, 'city': cs.city, 'phone': '', 'inn': '',
            'default_working_hours': cs.default_working_hours, 'default_vacation_days': 21,
            'default_probation_months': 3, 'next_registry_number': cs.next_registry_number,
            'order_start_number': cs.order_start_number, 'contract_start_number': cs.contract_start_number,
        }
        data.update(extra)
        self.client.post(reverse('settings'), data)

    def test_default_numbering_starts_at_one(self):
        self.assertEqual(Order.generate_next_number('HIRE', self.year), "1")

    def test_order_start_number_from_settings(self):
        self._save(order_start_number='5')
        self.assertEqual(Order.generate_next_number('HIRE', self.year), "5")

    def test_order_numbering_continues_after_start(self):
        self._save(order_start_number='5')
        Order.objects.create(order_type='HIRE', order_number="5", basis='x')
        self.assertEqual(Order.generate_next_number('HIRE', self.year), "6")

    def test_order_numbers_are_one_sequence_for_all_types(self):
        Order.objects.create(order_type='HIRE', order_number="1", basis='x')
        Order.objects.create(order_type='LEAVE', order_number="2", basis='x')
        self.assertEqual(Order.generate_next_number('DISMISSAL', self.year), "3")

    def test_order_numbering_restarts_each_new_year(self):
        Order.objects.create(order_type='HIRE', order_number="92", order_date=datetime.date(2026, 12, 31), basis='x')
        self.assertEqual(Order.generate_next_number('HIRE', 2026), "93")
        self.assertEqual(Order.generate_next_number('HIRE', 2027), "1")

    def test_start_number_does_not_apply_to_other_year(self):
        self._save(order_start_number='5')
        self.assertEqual(Order.generate_next_number('HIRE', self.year + 1), "1")

    def test_contract_numbering_format_and_yearly_restart(self):
        from apps.orders.models import Contract
        self.assertEqual(Contract.generate_next_number(2026), "01/2026")
        emp = Employee.objects.create(
            first_name='A', last_name='B', birth_date=datetime.date(1990, 1, 1),
            passport_series_number='AA1234567', pinfl='12345678901234', address_residential='x',
            phone='+998900000000', hire_date=datetime.date(2026, 1, 1))
        from apps.employees.models import Employment
        from apps.structure.models import Department, Position, StaffUnit
        d = Department.objects.create(name='d'); p = Position.objects.create(department=d, title='p')
        u = StaffUnit.objects.create(department=d, position=p, quantity=Decimal('1'), salary=Decimal('1'))
        emp_job = Employment.objects.create(employee=emp, department=d, position=p, staff_unit=u,
                                            start_date=datetime.date(2026, 12, 31), salary=Decimal('1'), rate=Decimal('1'))
        Contract.objects.create(contract_number="45/2026", contract_date=datetime.date(2026, 12, 31),
                                employee=emp, employment=emp_job, salary=Decimal('1'))
        self.assertEqual(Contract.generate_next_number(2026), "46/2026")
        self.assertEqual(Contract.generate_next_number(2027), "01/2027")

    def test_contract_start_number_from_settings(self):
        from apps.orders.models import Contract
        self._save(contract_start_number='7')
        self.assertEqual(Contract.generate_next_number(self.year), f"07/{self.year}")


class RegistryNumberUniquenessTestCase(TestCase):
    def test_assign_skips_taken_numbers(self):
        from apps.core.utils import assign_registry_number
        cs = CompanySettings.get_settings()
        cs.next_registry_number = 1
        cs.save()
        emp = Employee.objects.create(
            first_name='A', last_name='B', birth_date=datetime.date(1990, 1, 1),
            passport_series_number='AA1234567', pinfl='12345678901234', address_residential='x',
            phone='+998900000000', hire_date=datetime.date(2026, 1, 1), registry_number=1)
        other = Employee(first_name='C', last_name='D')
        self.assertEqual(assign_registry_number(other), 2)
        cs.refresh_from_db()
        self.assertEqual(cs.next_registry_number, 3)
