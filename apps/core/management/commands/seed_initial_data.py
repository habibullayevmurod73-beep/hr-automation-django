"""Boshlang'ich ma'lumotlarni (rollar, namunaviy tuzilma, bo'shatish sabablari) yuklash komandasi."""

from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from apps.structure.models import Department, Position, StaffUnit
from apps.employees.models import DismissalReason

User = get_user_model()

class Command(BaseCommand):
    help = "Tizim uchun boshlang'ich ma'lumotlarni bazaga yuklash"

    def handle(self, *args, **options):
        self.stdout.write("Boshlang'ich ma'lumotlar yuklanmoqda...")

        # 1. Foydalanuvchilar va rollar
        users_data = [
            {
                'username': 'admin',
                'first_name': 'Administrator',
                'last_name': 'Tizim',
                'email': 'admin@hr.uz',
                'password': 'admin12345Password!',
                'role': User.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
            },
            {
                'username': 'hr_manager',
                'first_name': 'Dilnoza',
                'last_name': 'Karimova',
                'email': 'hr@hr.uz',
                'password': 'hr12345Password!',
                'role': User.Role.HR,
                'is_staff': True,
                'is_superuser': False,
                'department_name': 'Kadrlar bo\'limi'
            },
            {
                'username': 'director',
                'first_name': 'Akmal',
                'last_name': 'Rashidov',
                'email': 'director@hr.uz',
                'password': 'director12345Password!',
                'role': User.Role.DIRECTOR,
                'is_staff': True,
                'is_superuser': False,
                'department_name': 'Boshqaruv'
            }
        ]

        for u in users_data:
            user_obj, created = User.objects.get_or_create(
                username=u['username'],
                defaults={
                    'first_name': u['first_name'],
                    'last_name': u['last_name'],
                    'email': u['email'],
                    'role': u['role'],
                    'is_staff': u['is_staff'],
                    'is_superuser': u['is_superuser'],
                    'department_name': u.get('department_name', '')
                }
            )
            if created:
                user_obj.set_password(u['password'])
                user_obj.save()
                self.stdout.write(self.style.SUCCESS(f"Foydalanuvchi yaratildi: {u['username']} (rol: {u['role']})"))
            else:
                self.stdout.write(f"Foydalanuvchi allaqachon mavjud: {u['username']}")

        # 2. Bo'shatish sabablari (Mehnat kodeksi moddalari TEKSHIRILSIN bilan)
        reasons_data = [
            ("Xodimning tashabbusi bilan", "160-modda [TEKSHIRILSIN]", "Xodim o'z xohishiga ko'ra yozgan ariza asosida."),
            ("Tomonlarning kelishuviga ko'ra", "157-modda [TEKSHIRILSIN]", "Xodim va ish beruvchi o'rtasidagi o'zaro kelishuv bitimi asosida."),
            ("Mehnat shartnomasi muddatining tugashi munosabati bilan", "158-modda [TEKSHIRILSIN]", "Muddatli mehnat shartnomasining muddati tugashi munosabati bilan."),
            ("Ish beruvchining tashabbusi: xodimlar soni yoki shtati qisqarganligi", "161-modda 2-qism 1-band [TEKSHIRILSIN]", "Tashkiliy-tuzilmaviy o'zgarishlar va shtat qisqarishi munosabati bilan."),
            ("Ish beruvchining tashabbusi: malakasi yetarli emasligi sababli egallab turgan lavozimiga noloyiqligi", "161-modda 2-qism 2-band [TEKSHIRILSIN]", "Attestatsiya natijalariga asosan malaka talablariga javob bermasligi."),
            ("Ish beruvchining tashabbusi: mehnat majburiyatlarini muntazam ravishda buzganligi", "161-modda 2-qism 3-band [TEKSHIRILSIN]", "Ilgari intizomiy jazo qo'llanilgan xodim tomonidan takroriy qoidabuzarlik sodir etilganda."),
            ("Ish beruvchining tashabbusi: mehnat majburiyatlarini bir marta qo'pol ravishda buzganligi", "161-modda 2-qism 4-band [TEKSHIRILSIN]", "Ichki mehnat tartibi qoidalarida ko'rsatilgan bir martalik qo'pol qoidabuzarlik."),
            ("Tomonlar ixtiyoriga bog'liq bo'lmagan holatlar bo'yicha", "168-modda [TEKSHIRILSIN]", "Harbiy xizmatga chaqirilish yoki sud hukmi qonuniy kuchga kirganligi munosabati bilan."),
        ]

        for name, article, desc in reasons_data:
            obj, created = DismissalReason.objects.get_or_create(
                name=name,
                defaults={
                    'labor_code_article': article,
                    'description': desc,
                    'is_active': True
                }
            )
            if created:
                self.stdout.write(f"Bo'shatish sababi qo'shildi: {name}")

        # 3. Namunaviy tashkiliy tuzilma (Bo'limlar va Lavozimlar)
        dep_mamuriyat, _ = Department.objects.get_or_create(
            name="Boshqaruv va ma'muriyat",
            defaults={'short_name': 'Ma\'muriyat', 'order': 1}
        )
        dep_kadrlar, _ = Department.objects.get_or_create(
            name="Kadrlar bo'limi",
            defaults={'short_name': 'Kadrlar', 'order': 2}
        )
        dep_moliya, _ = Department.objects.get_or_create(
            name="Buxgalteriya va moliya bo'limi",
            defaults={'short_name': 'Moliya', 'order': 3}
        )
        dep_ishlab, _ = Department.objects.get_or_create(
            name="Ishlab chiqarish sexi",
            defaults={'short_name': 'Sex', 'order': 4}
        )
        dep_ombor, _ = Department.objects.get_or_create(
            name="Omborxona va logistika bo'limi",
            defaults={'short_name': 'Omborxona', 'order': 5}
        )

        positions_data = [
            (dep_mamuriyat, "Bosh direktor", "Rahbar", Decimal('15000000.00'), Decimal('1.0')),
            (dep_kadrlar, "Kadrlar bo'limi boshlig'i", "Menejer", Decimal('8000000.00'), Decimal('1.0')),
            (dep_kadrlar, "Kadrlar bo'yicha inspektor", "Mutaxassis", Decimal('5000000.00'), Decimal('2.0')),
            (dep_moliya, "Bosh hisobchi", "Rahbar", Decimal('10000000.00'), Decimal('1.0')),
            (dep_moliya, "Hisobchi", "Mutaxassis", Decimal('6000000.00'), Decimal('2.0')),
            (dep_ishlab, "Sex boshlig'i", "Rahbar", Decimal('9000000.00'), Decimal('1.0')),
            (dep_ishlab, "Katta usta / Texnolog", "Mutaxassis", Decimal('7000000.00'), Decimal('2.0')),
            (dep_ishlab, "Stanok operatori", "Ishchi", Decimal('4500000.00'), Decimal('5.0')),
            (dep_ombor, "Ombor mudiri", "Rahbar", Decimal('6500000.00'), Decimal('1.0')),
            (dep_ombor, "Yuk ortuvchi-tushiruvchi", "Ishchi", Decimal('3500000.00'), Decimal('3.0')),
        ]

        for dep, title, cat, sal, qty in positions_data:
            pos, _ = Position.objects.get_or_create(
                department=dep,
                title=title,
                defaults={
                    'category': cat,
                    'base_salary': sal,
                    'is_active': True
                }
            )
            StaffUnit.objects.get_or_create(
                department=dep,
                position=pos,
                defaults={
                    'quantity': qty,
                    'salary': sal,
                    'bonus': Decimal('0.00'),
                    'is_active': True
                }
            )

        self.stdout.write(self.style.SUCCESS("Barcha boshlang'ich ma'lumotlar muvaffaqiyatli yuklandi!"))
