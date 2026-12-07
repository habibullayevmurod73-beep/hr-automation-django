"""Buyruqlar, mehnat shartnomalari va lavozim yo'riqnomalari modellari."""

import datetime
from django.db import models
from django.conf import settings
from django.utils import timezone
from apps.core.models import BaseModel

class Order(BaseModel):
    """Buyruq modeli."""
    class OrderType(models.TextChoices):
        HIRE = 'HIRE', 'Ishga qabul qilish'
        TRANSFER = 'TRANSFER', 'Boshqa lavozimga / bo\'limga o\'tkazish'
        LEAVE = 'LEAVE', 'Mehnat ta\'tili'
        TRIP = 'TRIP', 'Xizmat safari'
        BONUS = 'BONUS', 'Rag\'batlantirish'
        DISCIPLINARY = 'DISCIPLINARY', 'Intizomiy jazo'
        SALARY_CHANGE = 'SALARY_CHANGE', 'Ish haqini o\'zgartirish'
        DISMISSAL = 'DISMISSAL', 'Mehnat shartnomasini bekor qilish (ishdan bo\'shatish)'
        OTHER = 'OTHER', 'Boshqa buyruq'

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Qoralama'
        APPROVED = 'APPROVED', 'Tasdiqlangan'
        CANCELLED = 'CANCELLED', 'Bekor qilingan'

    order_number = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Buyruq raqami"
    )
    order_date = models.DateField(
        default=timezone.now,
        verbose_name="Buyruq sanasi"
    )
    start_date = models.DateField(
        null=True, blank=True,
        verbose_name="Boshlanish sanasi",
        help_text="Masalan: ta'til/safar boshlanish sanasi yoki ishga qabul sanasi"
    )
    end_date = models.DateField(
        null=True, blank=True,
        verbose_name="Tugash sanasi",
        help_text="Masalan: ta'til/safar tugash sanasi yoki ishdan bo'shatish sanasi"
    )
    order_type = models.CharField(
        max_length=30,
        choices=OrderType.choices,
        verbose_name="Buyruq turi"
    )
    employee = models.ForeignKey(
        'employees.Employee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
        verbose_name="Tegishli xodim"
    )
    basis = models.TextField(
        verbose_name="Buyruq asosi",
        help_text="Masalan: Xodim arizasi, mehnat shartnomasi, bosh direktor bildiruvnomasi"
    )
    extra_data = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Buyruq parametrlari (JSON)"
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name="Buyruq holati"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_orders',
        verbose_name="Yaratgan foydalanuvchi"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_orders',
        verbose_name="Tasdiqlagan foydalanuvchi"
    )
    approved_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Tasdiqlangan vaqti"
    )
    generated_docx = models.FileField(
        upload_to='generated/orders/%Y/%m/',
        null=True,
        blank=True,
        verbose_name="Yaratilgan .docx fayli"
    )

    class Meta:
        verbose_name = "Buyruq"
        verbose_name_plural = "Buyruqlar reyestri"
        ordering = ['-order_date', '-id']

    def __str__(self):
        return f"Buyruq №{self.order_number or 'Qoralama'} ({self.get_order_type_display()}) - {self.order_date}"

    @classmethod
    def generate_next_number(cls, order_type: str = '', year: int | None = None) -> str:
        """Navbatdagi buyruq raqami — oddiy tartib raqami ("1", "2", ... "92").
        Har bir yil uchun 1 dan qayta boshlanadi; Sozlamalardagi boshlanish raqami
        faqat u belgilangan yil uchun amal qiladi. Turi (ishga qabul, ta'til va h.k.)
        raqamlashga ta'sir qilmaydi — yil bo'yicha yagona ketma-ketlik."""
        import re
        from apps.core.models import CompanySettings

        if not year:
            year = timezone.now().year

        # Eski "01-K/2026" ko'rinishidagi raqamlar ham hisobga olinadi
        pattern = re.compile(r"^(\d+)(?:-[A-Z]/\d{4})?$")
        existing = cls.objects.filter(order_date__year=year).values_list('order_number', flat=True)   # o'chirilganlar hisobga olinmaydi
        numbers = [int(m.group(1)) for m in (pattern.match(n) for n in existing) if m]

        start = CompanySettings.get_settings().start_number_for('order_start_number', year)
        return str(max(max(numbers) + 1 if numbers else 1, start))

    def save(self, *args, **kwargs):
        """Buyruq tasdiqlanganda yoki raqam bo'lmasa avtomatik raqam berish."""
        if not self.order_number and self.status == self.Status.APPROVED:
            year = self.order_date.year if self.order_date else timezone.now().year
            self.order_number = self.generate_next_number(self.order_type, year)
            if not self.approved_at:
                self.approved_at = timezone.now()
        super().save(*args, **kwargs)

class Contract(BaseModel):
    """Mehnat shartnomasi modeli."""
    contract_number = models.CharField(max_length=50, verbose_name="Shartnoma raqami")
    contract_date = models.DateField(default=timezone.now, verbose_name="Tuzilgan sanasi")
    employee = models.ForeignKey(
        'employees.Employee',
        on_delete=models.CASCADE,
        related_name='contracts',
        verbose_name="Xodim"
    )
    employment = models.OneToOneField(
        'employees.Employment',
        on_delete=models.CASCADE,
        related_name='contract',
        verbose_name="Mehnat munosabati"
    )
    contract_type = models.CharField(
        max_length=20,
        default='INDEFINITE',
        verbose_name="Shartnoma turi"
    )
    term_months = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Shartnoma muddati (oy)"
    )
    probation_months = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Sinov muddati (oy)"
    )
    salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Oylik maoshi (so'm)"
    )
    working_hours = models.CharField(
        max_length=100,
        default="Haftasiga 40 soat (5 kunlik)",
        verbose_name="Ish vaqti rejimi"
    )
    vacation_days = models.PositiveSmallIntegerField(
        default=21,
        verbose_name="Yillik asosiy ta'til kunlari",
        help_text="Mehnat kodeksiga ko'ra kamida 21 kalendar kun [TEKSHIRILSIN]"
    )
    generated_docx = models.FileField(
        upload_to='generated/contracts/%Y/%m/',
        null=True,
        blank=True,
        verbose_name="Yaratilgan shartnoma .docx"
    )

    class Meta:
        verbose_name = "Mehnat shartnomasi"
        verbose_name_plural = "Mehnat shartnomalari"
        ordering = ['-contract_date', '-id']

    def __str__(self):
        return f"Shartnoma №{self.contract_number} - {self.employee.full_name}"

    @classmethod
    def generate_next_number(cls, year: int) -> str:
        """Navbatdagi shartnoma raqami: "01/2026" ko'rinishida. Har yili 1 dan qayta
        boshlanadi; Sozlamalardagi boshlanish raqami faqat belgilangan yil uchun amal qiladi."""
        import re
        from apps.core.models import CompanySettings

        # Eski "MS-2026/01" ko'rinishi ham hisobga olinadi
        pattern = re.compile(rf"^(?:MS-{year}/(\d+)|(\d+)\s*/{year})$")
        existing = cls.objects.filter(contract_date__year=year).values_list('contract_number', flat=True)   # o'chirilganlar hisobga olinmaydi
        numbers = []
        for n in existing:
            m = pattern.match(n or '')
            if m:
                numbers.append(int(m.group(1) or m.group(2)))

        start = CompanySettings.get_settings().start_number_for('contract_start_number', year)
        number = max(max(numbers) + 1 if numbers else 1, start)
        return f"{number:02d}/{year}"


class JobDescription(BaseModel):
    """Lavozim yo'riqnomasi modeli."""
    position = models.ForeignKey(
        'structure.Position',
        on_delete=models.PROTECT,
        related_name='job_descriptions',
        verbose_name="Lavozim"
    )
    employee = models.ForeignKey(
        'employees.Employee',
        on_delete=models.CASCADE,
        related_name='job_descriptions',
        verbose_name="Xodim"
    )
    employment = models.ForeignKey(
        'employees.Employment',
        on_delete=models.CASCADE,
        related_name='job_descriptions',
        verbose_name="Mehnat munosabati"
    )
    generated_docx = models.FileField(
        upload_to='generated/job_descriptions/%Y/%m/',
        null=True,
        blank=True,
        verbose_name="Yaratilgan yo'riqnoma .docx"
    )
    is_acknowledged = models.BooleanField(
        default=False,
        verbose_name="Xodim tanishtirildimi"
    )
    acknowledged_at = models.DateField(
        null=True,
        blank=True,
        verbose_name="Tanishtirilgan sana"
    )

    class Meta:
        verbose_name = "Lavozim yo'riqnomasi"
        verbose_name_plural = "Lavozim yo'riqnomalari"
        ordering = ['-id']

    def __str__(self):
        status = "Tanishtirilgan" if self.is_acknowledged else "Tanishtirilmagan"
        return f"{self.position.title} - {self.employee.full_name} ({status})"
