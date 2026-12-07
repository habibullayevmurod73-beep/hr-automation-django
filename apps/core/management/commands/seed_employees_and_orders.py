"""Namunaviy xodimlar, ish joylari va buyruqlarni bazaga kiritish komandasi."""

import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import Employee, Employment
from apps.orders.models import Order
from apps.accounts.models import User
from apps.orders.services import generate_order_docx


class Command(BaseCommand):
    help = "Namunaviy xodimlar, tayinlovlar va buyruqlarni yuklash"

    def handle(self, *args, **kwargs):
        self.stdout.write("Namunaviy kadrlar ma'lumotlari yuklanmoqda...")

        admin_user = User.objects.filter(role='ADMIN').first()

        # Bo'lim va lavozimlarni olish
        bux_dept = Department.objects.filter(name__icontains="Buxgalteriya").first()
        it_dept = Department.objects.filter(name__icontains="Axborot").first() or Department.objects.filter(name__icontains="IT").first()
        kadr_dept = Department.objects.filter(name__icontains="Kadrlar").first()
        prod_dept = Department.objects.filter(name__icontains="Ishlab").first()

        sample_employees = [
            {
                'first_name': 'Anvar',
                'last_name': 'Qodirov',
                'middle_name': 'Sobirovich',
                'gender': 'MALE',
                'birth_date': datetime.date(1985, 4, 12),
                'passport_series_number': 'AA1122334',
                'pinfl': '31204851234561',
                'phone': '+998901112233',
                'email': 'anvar.qodirov@example.uz',
                'address_residential': 'Toshkent sh., Yunusobod tumani, 4-mavze 12-uy',
                'education': 'BACHELOR',
                'specialty': 'Hisob va audit',
                'hire_date': datetime.date(2023, 2, 1),
                'dept': bux_dept,
            },
            {
                'first_name': 'Dilnoza',
                'last_name': 'Rahimova',
                'middle_name': 'Baxtiyorovna',
                'gender': 'FEMALE',
                'birth_date': datetime.date(1992, 8, 25),
                'passport_series_number': 'AB2233445',
                'pinfl': '42508921234562',
                'phone': '+998932223344',
                'email': 'dilnoza.rahimova@example.uz',
                'address_residential': 'Toshkent sh., Mirzo Ulug\'bek tumani, Qorasuv-1 8-uy',
                'education': 'BACHELOR',
                'specialty': 'Informatika va axborot texnologiyalari',
                'hire_date': datetime.date(2023, 6, 15),
                'dept': it_dept,
            },
            {
                'first_name': 'Sardor',
                'last_name': 'Umarov',
                'middle_name': 'Akromovich',
                'gender': 'MALE',
                'birth_date': datetime.date(1990, 11, 3),
                'passport_series_number': 'AC3344556',
                'pinfl': '30311901234563',
                'phone': '+998973334455',
                'email': 'sardor.umarov@example.uz',
                'address_residential': 'Toshkent sh., Chilonzor tumani, 9-mavze 44-uy',
                'education': 'MASTER',
                'specialty': 'Kadrlar boshqaruvi (HR Management)',
                'hire_date': datetime.date(2022, 10, 1),
                'dept': kadr_dept,
            },
            {
                'first_name': 'Nodira',
                'last_name': 'Karimova',
                'middle_name': 'Rustamovna',
                'gender': 'FEMALE',
                'birth_date': datetime.date(1996, 2, 18),
                'passport_series_number': 'AD4455667',
                'pinfl': '41802961234564',
                'phone': '+998994445566',
                'email': 'nodira.karimova@example.uz',
                'address_residential': 'Toshkent vil., Zangiota tumani, Guliston qishlog\'i',
                'education': 'SPECIALIZED',
                'specialty': 'Iqtisodchi-texnik',
                'hire_date': datetime.date(2024, 1, 10),
                'dept': prod_dept or bux_dept,
            },
        ]

        created_count = 0
        for item in sample_employees:
            dept = item.pop('dept')
            if not Employee.objects.filter(pinfl=item['pinfl']).exists():
                emp = Employee.objects.create(**item)
                created_count += 1

                # Shtat birligi topish yoki biriktirish
                if dept:
                    unit = StaffUnit.objects.filter(department=dept, is_active=True).first()
                    pos = unit.position if unit else Position.objects.filter(department=dept).first()
                    if pos:
                        Employment.objects.create(
                            employee=emp,
                            department=dept,
                            position=pos,
                            staff_unit=unit,
                            start_date=emp.hire_date,
                            salary=unit.salary if unit else Decimal('6000000'),
                            rate=Decimal('1.0'),
                            status='ACTIVE'
                        )

                        # Ishga qabul qilish buyrug'i yaratish
                        order = Order.objects.create(
                            order_type='HIRE',
                            order_number=Order.generate_next_number('HIRE', emp.hire_date.year),
                            order_date=emp.hire_date,
                            employee=emp,
                            status='APPROVED',
                            created_by=admin_user,
                            approved_by=admin_user,
                            basis='Xodimning arizasi va mehnat shartnomasi',
                            extra_data={
                                'content': f"{emp.full_name} {emp.hire_date.strftime('%d.%m.%Y')} yildan boshlab {dept.name} ga {pos.title} lavozimiga ishga qabul qilinsin."
                            }
                        )
                        # Word (.docx) yaratish
                        try:
                            generate_order_docx(order)
                        except Exception as e:
                            self.stderr.write(f"Word yaratishda ogohlantirish: {e}")

        self.stdout.write(self.style.SUCCESS(f"{created_count} nafar xodim va buyruqlar muvaffaqiyatli yuklandi!"))
