"""Excel eksport/import va Word generatsiya jarayonlari bo'yicha testlar."""

from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from apps.employees.models import Employee, Employment
from apps.structure.models import Department, Position, StaffUnit
from apps.orders.models import Order
from apps.employees.exports import export_employees_to_excel
from apps.structure.exports import export_staff_schedule_to_excel
from apps.employees.imports import generate_import_template
from apps.orders.services import generate_order_docx


class ExportAndDocxTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Buxgalteriya", short_name="Buxgalteriya")
        self.pos = Position.objects.create(department=self.dept, title="Bosh buxgalter", base_salary=Decimal('8000000'))
        self.staff_unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('1.0'), salary=Decimal('8000000'))
        
        self.emp = Employee.objects.create(
            first_name="Jasur",
            last_name="Aliyev",
            gender="MALE",
            birth_date="1988-03-20",
            passport_series_number="AA7654321",
            pinfl="32003881234567",
            phone="+998901234567",
            address_residential="Toshkent sh.",
            hire_date=timezone.now().date(),
            status="ACTIVE"
        )
        self.employment = Employment.objects.create(
            employee=self.emp,
            department=self.dept,
            position=self.pos,
            staff_unit=self.staff_unit,
            start_date=timezone.now().date(),
            salary=Decimal('8000000'),
            rate=Decimal('1.0'),
            status="ACTIVE"
        )
        self.order = Order.objects.create(
            order_type="HIRE",
            order_number="12-K/2026",
            order_date=timezone.now().date(),
            employee=self.emp,
            basis="Xodimning arizasi",
            extra_data={"content": "Aliyev Jasur Buxgalteriya bo'limiga bosh buxgalter lavozimiga ishga qabul qilinsin."}
        )

    def test_export_employees_excel(self):
        """Xodimlar Excel eksporti to'g'ri ishlashini tekshirish."""
        response = export_employees_to_excel()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertTrue(len(response.content) > 1000)

    def test_export_staff_schedule_excel(self):
        """Shtat jadvali Excel eksporti to'g'ri ishlashini tekshirish."""
        response = export_staff_schedule_to_excel()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertTrue(len(response.content) > 1000)

    def test_generate_import_template(self):
        """Excel namunaviy shablon generatsiyasi."""
        content = generate_import_template()
        self.assertTrue(len(content) > 1000)

    def test_generate_order_docx(self):
        """Buyruq uchun rasmiy Word (.docx) hujjati yaratilishini tekshirish."""
        url = generate_order_docx(self.order)
        self.assertTrue(url.endswith('.docx'))
        self.assertTrue(bool(self.order.generated_docx))
        self.assertTrue(self.order.generated_docx.size > 0)
