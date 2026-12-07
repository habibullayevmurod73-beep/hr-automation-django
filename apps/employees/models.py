"""Xodimlar, mehnat munosabatlari va bo'shatish sabablari modellari."""

from decimal import Decimal
import re
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.core.models import BaseModel
from apps.core.utils import format_fio_short

def validate_pinfl(value: str):
    """JShShIR (PINFL) 14 xonali raqam ekanligini tekshirish."""
    if value:
        clean_val = str(value).strip()
        if not re.match(r'^\d{14}$', clean_val):
            raise ValidationError("JShShIR (PINFL) aynan 14 ta raqamdan iborat bo'lishi kerak.")

def validate_passport(value: str):
    """Pasport seriyasi va raqami formati (masalan AA1234567 yoki FA1234567)."""
    if value:
        clean_val = str(value).strip().replace(" ", "").upper()
        if not re.match(r'^[A-Z]{2}\d{7}$', clean_val):
            raise ValidationError("Pasport seriyasi va raqami to'g'ri kiritilmadi (Namuna: AA1234567).")

class DismissalReason(BaseModel):
    """Mehnat shartnomasini bekor qilish (ishdan bo'shatish) asoslari ma'lumotnomasi."""
    name = models.CharField(max_length=255, verbose_name="Bo'shatish sababi nomi")
    labor_code_article = models.CharField(
        max_length=255,
        verbose_name="Mehnat kodeksi moddasi",
        help_text="Masalan: 161-modda 1-qismi [TEKSHIRILSIN]"
    )
    description = models.TextField(blank=True, verbose_name="Batafsil sharh")
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")

    class Meta:
        verbose_name = "Bo'shatish asosi"
        verbose_name_plural = "Bo'shatish asoslari"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.labor_code_article})"

class Employee(BaseModel):
    """Xodim modeli."""
    class Gender(models.TextChoices):
        MALE = 'MALE', 'Erkak'
        FEMALE = 'FEMALE', 'Ayol'

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Faol'
        ON_LEAVE = 'ON_LEAVE', 'Ta\'tilda'
        DISMISSED = 'DISMISSED', 'Bo\'shatilgan'

    class Education(models.TextChoices):
        SECONDARY = 'SECONDARY', 'O\'rta'
        SPECIALIZED = 'SPECIALIZED', 'O\'rta maxsus / Kasb-hunar'
        BACHELOR = 'BACHELOR', 'Oliy (Bakalavr)'
        MASTER = 'MASTER', 'Oliy (Magistr)'
        OTHER = 'OTHER', 'Boshqa'

    class MaritalStatus(models.TextChoices):
        SINGLE = 'SINGLE', 'Turmush qurmagan / Bo\'ydoq'
        MARRIED = 'MARRIED', 'Oilali'
        DIVORCED = 'DIVORCED', 'Ajrashgan'
        WIDOWED = 'WIDOWED', 'Beva'

    # 1. Shaxsiy ma'lumotlar
    first_name = models.CharField(max_length=100, verbose_name="Ismi")
    last_name = models.CharField(max_length=100, verbose_name="Familiyasi")
    middle_name = models.CharField(max_length=100, blank=True, verbose_name="Otasining ismi")
    
    birth_date = models.DateField(null=True, verbose_name="Tug'ilgan sanasi")
    birth_place = models.CharField(max_length=255, blank=True, verbose_name="Tug'ilgan joyi")
    gender = models.CharField(max_length=10, choices=Gender.choices, default=Gender.MALE, verbose_name="Jinsi")
    nationality = models.CharField(max_length=50, default="O'zbek", blank=True, verbose_name="Millati")
    citizenship = models.CharField(max_length=100, default="O'zbekiston Respublikasi", verbose_name="Fuqaroligi")

    # 2. Hujjat va identifikatsiya
    passport_series_number = models.CharField(
        max_length=20,
        validators=[validate_passport],
        verbose_name="Pasport seriyasi va raqami",
        help_text="Masalan: AA1234567"
    )
    passport_issue_date = models.DateField(null=True, blank=True, verbose_name="Pasport berilgan sana")
    passport_expiry_date = models.DateField(null=True, blank=True, verbose_name="Pasport amal qilish muddati")
    passport_issued_by = models.CharField(max_length=255, blank=True, verbose_name="Pasport bergan IIB/IIV")

    pinfl = models.CharField(
        max_length=14,
        validators=[validate_pinfl],
        verbose_name="JShShIR (PINFL)",
        help_text="14 xonali yagona identifikatsiya raqami"
    )
    inn = models.CharField(max_length=9, blank=True, verbose_name="STIR (INN)")
    inps = models.CharField(max_length=20, blank=True, verbose_name="ShJBPH (INPS) / YaTT")

    # 3. Aloqa va manzil
    address_residential = models.CharField(max_length=255, verbose_name="Yashash manzili")
    address_registered = models.CharField(max_length=255, blank=True, verbose_name="Ro'yxatdan o'tgan (propiska) manzili")
    phone = models.CharField(max_length=30, verbose_name="Telefon raqami")
    email = models.EmailField(blank=True, verbose_name="Elektron pochta")

    # 4. Ma'lumoti va mutaxassisligi
    education = models.CharField(max_length=20, choices=Education.choices, default=Education.BACHELOR, verbose_name="Ma'lumoti")
    institution = models.CharField(max_length=255, blank=True, verbose_name="Tamomlagan ta'lim muassasasi")
    specialty = models.CharField(max_length=200, blank=True, verbose_name="Mutaxassisligi")
    diploma_number = models.CharField(max_length=50, blank=True, verbose_name="Diplom raqami")

    # 5. Oilasi va harbiy hisob
    marital_status = models.CharField(max_length=20, choices=MaritalStatus.choices, default=MaritalStatus.SINGLE, verbose_name="Oilaviy holati")
    children_count = models.PositiveSmallIntegerField(default=0, verbose_name="Farzandlar soni")
    military_status = models.CharField(max_length=255, blank=True, verbose_name="Harbiy hisob ma'lumotlari")
    work_book_records = models.TextField(blank=True, verbose_name="Mehnat faoliyati / Mehnat daftarchasi")

    # 6. Rasm
    photo = models.ImageField(upload_to='photos/', null=True, blank=True, verbose_name="Xodim fotosurati")

    # 7. Holati va tabel
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, verbose_name="Holati")
    hire_date = models.DateField(verbose_name="Ishga qabul qilingan sana")
    dismissal_date = models.DateField(null=True, blank=True, verbose_name="Ishdan bo'shatilgan sana")
    tabel_number = models.CharField(max_length=20, unique=True, verbose_name="Tabel raqami")
    registry_number = models.PositiveIntegerField(
        null=True, blank=True, unique=True,
        verbose_name="Ro'yxat nomeri",
        help_text="Buyruqlarda ko'rsatiladigan ketma-ket ro'yxat raqami (Sozlamalarda boshqariladi)"
    )

    class Meta:
        verbose_name = "Xodim"
        verbose_name_plural = "Xodimlar"
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f"{self.full_name} ({self.tabel_number})"

    @property
    def full_name(self) -> str:
        """To'liq F.I.O."""
        parts = [self.last_name, self.first_name, self.middle_name]
        return " ".join([p.strip() for p in parts if p]).strip()

    @property
    def short_name(self) -> str:
        """Qisqa F.I.O. (Aliyev A.A.)."""
        return format_fio_short(self.last_name, self.first_name, self.middle_name)

    @property
    def age(self) -> int | None:
        """Xodimning yoshi."""
        if not self.birth_date:
            return None
        today = timezone.now().date()
        return today.year - self.birth_date.year - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def current_employment(self):
        """Xodimning hozirgi faol ish joyi (Employment)."""
        return self.employments.filter(status='ACTIVE', is_deleted=False).first()

    @property
    def status_detail_display(self) -> str:
        """Joriy holatini batafsil ko'rsatadi: 'Ishlamoqda', 'Mehnat ta'tilida (sana dan)',
        'Ta'tildan qaytgan (sana - sana)' yoki 'Bo'shatilgan (sana)'.
        Tasdiqlangan LEAVE turidagi buyruqlarning boshlanish/tugash sanalariga asoslanadi."""
        today = timezone.now().date()

        if self.status == self.Status.DISMISSED:
            if self.dismissal_date:
                return f"Bo'shatilgan ({self.dismissal_date.strftime('%d.%m.%Y')})"
            return "Bo'shatilgan"

        leave_order = self.orders.filter(
            order_type='LEAVE', status='APPROVED', start_date__isnull=False
        ).order_by('-start_date').first()

        if leave_order:
            start = leave_order.start_date
            end = leave_order.end_date
            if start <= today and (end is None or end >= today):
                return f"Mehnat ta'tilida ({start.strftime('%d.%m.%Y')} dan)"
            if end and end < today and (today - end).days <= 30:
                return f"Ta'tildan qaytgan ({start.strftime('%d.%m.%Y')} - {end.strftime('%d.%m.%Y')})"

        return "Ishlamoqda"

    def clean(self):
        """Qat'iy biznes qoidalarini tekshirish."""
        # Bir xil JShShIR bilan ikkita faol xodim bo'lmasligi kerak
        if self.pinfl:
            clean_pinfl = self.pinfl.strip()
            existing = Employee.objects.filter(pinfl=clean_pinfl, status=self.Status.ACTIVE).exclude(pk=self.pk)
            if existing.exists():
                raise ValidationError({
                    'pinfl': f"Ushbu JShShIR ({clean_pinfl}) bilan tizimda faol xodim allaqachon mavjud: {existing.first().full_name}"
                })

        # Bir xil pasport bilan ikkita faol xodim bo'lmasligi kerak
        if self.passport_series_number:
            clean_passport = self.passport_series_number.strip().replace(" ", "").upper()
            existing_p = Employee.objects.filter(passport_series_number=clean_passport, status=self.Status.ACTIVE).exclude(pk=self.pk)
            if existing_p.exists():
                raise ValidationError({
                    'passport_series_number': f"Ushbu pasport ({clean_passport}) bilan faol xodim tizimda allaqachon mavjud: {existing_p.first().full_name}"
                })

    def save(self, *args, **kwargs):
        """Tabel raqamini avtomatik yaratish va saqlash."""
        if not self.tabel_number:
            # Eng katta tabel raqamini aniqlash
            last_emp = Employee.all_objects.order_by('-id').first()
            next_id = (last_emp.id + 1) if last_emp else 1
            self.tabel_number = f"TAB-{next_id:04d}"
            
        if self.passport_series_number:
            self.passport_series_number = self.passport_series_number.strip().replace(" ", "").upper()
            
        if self.pinfl:
            self.pinfl = self.pinfl.strip()

        # Tarixiy/to'liq bo'lmagan ma'lumotli xodimlar uchun: bo'sh qoldirilgan maydonlar tekshirilmaydi
        # (kiritilgan bo'lsa — formati tekshiriladi), shuning uchun keyin to'ldirish mumkin.
        optional_blank = [f for f in ('passport_series_number', 'pinfl', 'birth_date', 'address_residential', 'phone')
                          if not getattr(self, f)]
        self.full_clean(exclude=optional_blank)
        super().save(*args, **kwargs)

class Employment(BaseModel):
    """Mehnat munosabati (ish tarixi va lavozim birikishi)."""
    class ContractType(models.TextChoices):
        INDEFINITE = 'INDEFINITE', 'Muddatsiz mehnat shartnomasi'
        FIXED_TERM = 'FIXED_TERM', 'Muayyan muddatga tuzilgan shartnoma'
        SEASONAL = 'SEASONAL', 'Mavsumiy shartnoma'
        PART_TIME = 'PART_TIME', 'O\'rindoshlik asosida'

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Faol'
        TERMINATED = 'TERMINATED', 'Tugagan / Bo\'shatilgan'

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='employments',
        verbose_name="Xodim"
    )
    staff_unit = models.ForeignKey(
        'structure.StaffUnit',
        on_delete=models.PROTECT,
        related_name='employments',
        verbose_name="Shtat birligi"
    )
    position = models.ForeignKey(
        'structure.Position',
        on_delete=models.PROTECT,
        related_name='employments',
        verbose_name="Lavozim"
    )
    department = models.ForeignKey(
        'structure.Department',
        on_delete=models.PROTECT,
        related_name='employments',
        verbose_name="Bo'lim"
    )
    salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Oylik maoshi (so'm)"
    )
    rate = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=Decimal('1.00'),
        verbose_name="Stavka (1.0, 0.5 va h.k.)"
    )
    contract_type = models.CharField(
        max_length=20,
        choices=ContractType.choices,
        default=ContractType.INDEFINITE,
        verbose_name="Shartnoma turi"
    )
    start_date = models.DateField(verbose_name="Boshlanish sanasi")
    end_date = models.DateField(null=True, blank=True, verbose_name="Tugash sanasi")
    probation_period = models.PositiveSmallIntegerField(default=0, verbose_name="Sinov muddati (oy)")
    work_schedule = models.CharField(
        max_length=100,
        default="5 kunlik ish haftasi, 8 soat",
        verbose_name="Ish rejimi"
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        verbose_name="Holati"
    )

    @property
    def effective_salary(self) -> Decimal:
        """Xodimning oyligi: qabul paytida yozilgan bo'lsa — shu, yozilmagan (0) bo'lsa — lavozim bo'yicha standart oklad."""
        if self.salary and self.salary > 0:
            return self.salary
        return self.staff_unit.effective_salary

    class Meta:
        verbose_name = "Mehnat munosabati"
        verbose_name_plural = "Mehnat munosabatlari"
        ordering = ['-start_date']

    def __str__(self):
        return f"{self.employee.full_name} - {self.position.title} ({self.rate} stavka)"
