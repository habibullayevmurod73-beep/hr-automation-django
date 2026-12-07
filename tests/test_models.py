"""1-bosqich modellari va utilitalari bo'yicha avtomatik testlar."""

import datetime
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from apps.core.models import AuditLog, DocumentTemplate
from apps.core.utils import format_date_uz, amount_to_words_uz, format_currency_uz, format_fio_short
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import Employee, Employment, DismissalReason
from apps.orders.models import Order

User = get_user_model()

class CoreUtilsTestCase(TestCase):
    """O'zbek tilidagi yordamchi funksiyalar testi."""

    def test_format_date_uz(self):
        d = datetime.date(2026, 9, 21)
        self.assertEqual(format_date_uz(d), "2026-yil 21-sentabr")

    def test_format_fio_short(self):
        short = format_fio_short("Karimov", "Anvar", "Rustamovich")
        self.assertEqual(short, "Karimov A. R.")

    def test_amount_to_words_uz(self):
        self.assertEqual(amount_to_words_uz(5000000), "besh million")
        self.assertEqual(amount_to_words_uz(1234567), "bir million ikki yuz o'ttiz to'rt ming besh yuz oltmish yetti")
        self.assertEqual(amount_to_words_uz(0), "nol")

    def test_format_currency_uz(self):
        res = format_currency_uz(5000000)
        self.assertEqual(res, "5 000 000 (besh million) so'm")

class StructureModelsTestCase(TestCase):
    """Tashkiliy tuzilma va shtat birligi testlari."""

    def setUp(self):
        self.dep = Department.objects.create(name="Ishlab chiqarish", short_name="Sex")
        self.pos = Position.objects.create(
            department=self.dep,
            title="Operator",
            base_salary=Decimal('5000000.00')
        )
        self.staff_unit = StaffUnit.objects.create(
            department=self.dep,
            position=self.pos,
            quantity=Decimal('2.00'),
            salary=Decimal('5000000.00'),
            bonus=Decimal('500000.00')
        )

    def test_staff_unit_vacancies(self):
        """Dastlab bo'sh o'rinlar to'liq 2.0 bo'lishi kerak."""
        self.assertEqual(self.staff_unit.quantity, Decimal('2.00'))
        self.assertEqual(self.staff_unit.filled_quantity, Decimal('0.00'))
        self.assertEqual(self.staff_unit.vacant_quantity, Decimal('2.00'))
        self.assertTrue(self.staff_unit.has_vacancy)
        self.assertEqual(self.staff_unit.total_monthly_fund, Decimal('11000000.00'))

    def test_department_staff_counts(self):
        self.assertEqual(self.dep.total_staff_count, Decimal('2.00'))
        self.assertEqual(self.dep.total_vacant_count, Decimal('2.00'))

class EmployeeModelsTestCase(TestCase):
    """Xodimlar modeli va biznes qoidalari testi."""

    def setUp(self):
        self.dep = Department.objects.create(name="Buxgalteriya", short_name="Bux")
        self.pos = Position.objects.create(department=self.dep, title="Hisobchi")
        self.staff_unit = StaffUnit.objects.create(
            department=self.dep,
            position=self.pos,
            quantity=Decimal('1.00'),
            salary=Decimal('6000000.00')
        )

    def test_employee_creation_and_tabel_number(self):
        emp = Employee.objects.create(
            first_name="Jasur",
            last_name="Toshmatov",
            birth_date=datetime.date(1995, 5, 15),
            passport_series_number="AA7654321",
            pinfl="12345678901234",
            address_residential="Toshkent sh.",
            phone="+998901234567",
            hire_date=datetime.date(2026, 1, 10)
        )
        self.assertTrue(emp.tabel_number.startswith("TAB-"))
        self.assertEqual(emp.full_name, "Toshmatov Jasur")
        self.assertEqual(emp.short_name, "Toshmatov J.")

    def test_invalid_pinfl_validation(self):
        """14 xonali bo'lmagan JShShIR rad etilishi kerak."""
        emp = Employee(
            first_name="Ali",
            last_name="Valiyev",
            birth_date=datetime.date(1990, 1, 1),
            passport_series_number="AA1112233",
            pinfl="12345",  # Noto'g'ri (faqat 5 raqam)
            address_residential="Toshkent",
            phone="+998901112233",
            hire_date=datetime.date(2026, 1, 1)
        )
        with self.assertRaises(ValidationError):
            emp.full_clean()

    def test_duplicate_active_pinfl_validation(self):
        """Bir xil JShShIR bilan ikkita faol xodim qo'shib bo'lmaydi."""
        Employee.objects.create(
            first_name="Sobir",
            last_name="Aliyev",
            birth_date=datetime.date(1992, 3, 20),
            passport_series_number="AA9998877",
            pinfl="32003921234567",
            address_residential="Samarqand",
            phone="+998909998877",
            hire_date=datetime.date(2026, 1, 1)
        )
        duplicate_emp = Employee(
            first_name="Nodir",
            last_name="Aliyev",
            birth_date=datetime.date(1994, 6, 10),
            passport_series_number="AB1234567",
            pinfl="32003921234567",  # Takroriy JShShIR
            address_residential="Samarqand",
            phone="+998907778899",
            hire_date=datetime.date(2026, 2, 1)
        )
        with self.assertRaises(ValidationError):
            duplicate_emp.save()

    def test_employment_fills_staff_unit(self):
        """Xodim mehnat munosabati biriktirilganda shtat birligi band bo'ladi."""
        emp = Employee.objects.create(
            first_name="Zafar",
            last_name="Qodirov",
            birth_date=datetime.date(1988, 8, 8),
            passport_series_number="AA5554433",
            pinfl="12345678909876",
            address_residential="Toshkent",
            phone="+998931234567",
            hire_date=datetime.date(2026, 1, 1)
        )
        self.assertEqual(self.staff_unit.vacant_quantity, Decimal('1.00'))

        Employment.objects.create(
            employee=emp,
            staff_unit=self.staff_unit,
            position=self.pos,
            department=self.dep,
            salary=Decimal('6000000.00'),
            rate=Decimal('1.00'),
            start_date=datetime.date(2026, 1, 1)
        )

        self.assertEqual(self.staff_unit.filled_quantity, Decimal('1.00'))
        self.assertEqual(self.staff_unit.vacant_quantity, Decimal('0.00'))
        self.assertFalse(self.staff_unit.has_vacancy)

    def test_soft_delete(self):
        """O'chirilgan xodim bazadan yo'qolmaydi, arxivlanadi."""
        emp = Employee.objects.create(
            first_name="Dilshod",
            last_name="Ergashev",
            birth_date=datetime.date(1993, 4, 12),
            passport_series_number="AA3332211",
            pinfl="98765432101234",
            address_residential="Farg'ona",
            phone="+998911234567",
            hire_date=datetime.date(2026, 3, 1)
        )
        emp_id = emp.id
        emp.delete()

        # Standart objects menejerida ko'rinmaydi
        self.assertFalse(Employee.objects.filter(id=emp_id).exists())
        # all_objects da mavjud va is_deleted=True
        archived = Employee.all_objects.get(id=emp_id)
        self.assertTrue(archived.is_deleted)
        self.assertIsNotNone(archived.deleted_at)

class OrderModelsTestCase(TestCase):
    """Buyruqlar modeli testi."""

    def test_order_number_auto_generation(self):
        order = Order.objects.create(
            order_type=Order.OrderType.HIRE,
            basis="Yozma ariza",
            status=Order.Status.APPROVED
        )
        self.assertEqual(order.order_number, "1")
        self.assertIsNotNone(order.approved_at)

class AuditLogTestCase(TestCase):
    """Audit jurnali avtomatik ishlashi testi."""

    def test_audit_log_created_on_model_change(self):
        dep = Department.objects.create(name="Texnik bo'lim", short_name="TB")
        # Audit log yozilganligini tekshirish
        log = AuditLog.objects.filter(model_name="Department", object_id=str(dep.pk)).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.action, 'CREATE')

        # Tahrirlash
        dep.name = "Axborot texnologiyalari bo'limi"
        dep.save()

        update_log = AuditLog.objects.filter(model_name="Department", object_id=str(dep.pk), action='UPDATE').first()
        self.assertIsNotNone(update_log)
        self.assertIn('name', update_log.changes)


class EmployeeStatusDisplayTestCase(TestCase):
    """Xodimning 'Joriy holati' (status_detail_display) hisoblanishi testi."""

    def setUp(self):
        self.emp = Employee.objects.create(
            first_name="Nodir",
            last_name="Ergashev",
            birth_date=datetime.date(1990, 1, 1),
            passport_series_number="AA1231231",
            pinfl="12312312312312",
            address_residential="Toshkent",
            phone="+998901112233",
            hire_date=datetime.date(2026, 1, 1)
        )

    def test_status_active(self):
        self.assertEqual(self.emp.status_detail_display, "Ishlamoqda")

    def test_status_dismissed(self):
        self.emp.status = Employee.Status.DISMISSED
        self.emp.dismissal_date = datetime.date(2026, 5, 10)
        self.emp.save()
        self.assertIn("Bo'shatilgan", self.emp.status_detail_display)
        self.assertIn("10.05.2026", self.emp.status_detail_display)

    def test_status_currently_on_leave(self):
        today = timezone.now().date()
        Order.objects.create(
            order_type=Order.OrderType.LEAVE,
            employee=self.emp,
            basis="Ariza",
            status=Order.Status.APPROVED,
            start_date=today - datetime.timedelta(days=2),
            end_date=today + datetime.timedelta(days=5),
        )
        self.assertIn("Mehnat ta'tilida", self.emp.status_detail_display)

    def test_status_recently_returned_from_leave(self):
        today = timezone.now().date()
        Order.objects.create(
            order_type=Order.OrderType.LEAVE,
            employee=self.emp,
            basis="Ariza",
            status=Order.Status.APPROVED,
            start_date=today - datetime.timedelta(days=20),
            end_date=today - datetime.timedelta(days=5),
        )
        self.assertIn("Ta'tildan qaytgan", self.emp.status_detail_display)


class OrderApproveViewTestCase(TestCase):
    """Buyruqni tasdiqlash orqali xodim holatini o'zgartirish testi
    (avvalgi Order.start_date/end_date maydonlari yo'qligi sababli
    ishdan bo'shatishni tasdiqlash doim xato bergan edi)."""

    def setUp(self):
        self.user = User.objects.create_user(username='approve_test', password='TestPass123!', role='ADMIN')
        self.client = Client()
        self.client.login(username='approve_test', password='TestPass123!')

        self.dept = Department.objects.create(name="Bo'lim")
        self.pos = Position.objects.create(department=self.dept, title="Lavozim")
        self.staff_unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('1.0'), salary=Decimal('5000000'))
        self.emp = Employee.objects.create(
            first_name="Aziz",
            last_name="Yusupov",
            birth_date=datetime.date(1990, 1, 1),
            passport_series_number="AA4564564",
            pinfl="45645645645645",
            address_residential="Toshkent",
            phone="+998904445566",
            hire_date=datetime.date(2026, 1, 1),
            status=Employee.Status.ACTIVE,
        )
        Employment.objects.create(
            employee=self.emp, department=self.dept, position=self.pos, staff_unit=self.staff_unit,
            start_date=datetime.date(2026, 1, 1), salary=Decimal('5000000'), rate=Decimal('1.0'),
            status=Employment.Status.ACTIVE,
        )

    def test_approve_dismissal_order_no_longer_crashes(self):
        order = Order.objects.create(
            order_type=Order.OrderType.DISMISSAL,
            employee=self.emp,
            basis="Xodimning arizasi",
            end_date=datetime.date(2026, 6, 1),
        )
        response = self.client.get(reverse('order_approve', args=[order.pk]))
        self.assertEqual(response.status_code, 302)

        order.refresh_from_db()
        self.emp.refresh_from_db()
        self.assertEqual(order.status, Order.Status.APPROVED)
        self.assertEqual(self.emp.status, 'DISMISSED')
        self.assertEqual(self.emp.dismissal_date, datetime.date(2026, 6, 1))

