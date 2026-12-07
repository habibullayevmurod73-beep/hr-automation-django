"""Tashkiliy tuzilma: Bo'lim, Lavozim va Shtat birligi modellari."""

from decimal import Decimal
from django.db import models
from apps.core.models import BaseModel

class Department(BaseModel):
    """Bo'lim modeli."""
    name = models.CharField(max_length=200, verbose_name="Bo'lim nomi")
    short_name = models.CharField(max_length=50, blank=True, verbose_name="Qisqa nomi")
    parent = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='children',
        verbose_name="Yuqori bo'lim"
    )
    head = models.ForeignKey(
        'employees.Employee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='headed_departments',
        verbose_name="Bo'lim rahbari"
    )
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")
    order = models.PositiveIntegerField(default=0, verbose_name="Tartib raqami")
    document_name = models.CharField(
        max_length=255, blank=True, verbose_name="Hujjatlardagi nomi",
        help_text="Shtat ro'yxati sarlavhasida chiqadigan nom (masalan: Boshqaruv xodimlari). Bo'sh bo'lsa — bo'lim nomi.")

    class Meta:
        verbose_name = "Bo'lim"
        verbose_name_plural = "Bo'limlar"
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    @property
    def total_staff_count(self) -> Decimal:
        """Bo'limdagi jami shtat birliklari soni."""
        return sum((unit.quantity for unit in self.staff_units.filter(is_deleted=False)), Decimal('0.0'))

    @property
    def total_filled_count(self) -> Decimal:
        """Bo'limdagi jami band shtat birliklari soni."""
        return sum((unit.filled_quantity for unit in self.staff_units.filter(is_deleted=False)), Decimal('0.0'))

    @property
    def total_vacant_count(self) -> Decimal:
        """Bo'limdagi jami bo'sh shtat birliklari soni."""
        return self.total_staff_count - self.total_filled_count

class Position(BaseModel):
    """Lavozim modeli."""
    title = models.CharField(max_length=200, verbose_name="Lavozim nomi")
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='positions',
        verbose_name="Tegishli bo'lim"
    )
    category = models.CharField(max_length=50, blank=True, verbose_name="Toifa / Razryad")
    base_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name="Boshlang'ich oklad (so'm)"
    )
    job_description_template = models.ForeignKey(
        'core.DocumentTemplate',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='positions',
        limit_choices_to={'template_type': 'JOB_DESCRIPTION'},
        verbose_name="Lavozim yo'riqnomasi shabloni"
    )
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")
    document_order = models.PositiveSmallIntegerField(
        default=100, verbose_name="Ro'yxatdagi tartibi",
        help_text="Shtat ro'yxatida lavozimlar shu tartibda joylashadi (kichik raqam — yuqorida).")

    @property
    def default_salary(self) -> Decimal:
        """Lavozimning standart oklad: avval shtat birligidagi, bo'lmasa — lavozimning boshlang'ich okladi."""
        unit = self.staff_units.filter(is_deleted=False, salary__gt=0).first()
        return unit.salary if unit else self.base_salary

    class Meta:
        verbose_name = "Lavozim"
        verbose_name_plural = "Lavozimlar"
        ordering = ['department', 'title']

    def __str__(self):
        return f"{self.title} ({self.department.name})"

class StaffUnit(BaseModel):
    """Shtat birligi modeli."""
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name='staff_units',
        verbose_name="Bo'lim"
    )
    position = models.ForeignKey(
        Position,
        on_delete=models.PROTECT,
        related_name='staff_units',
        verbose_name="Lavozim"
    )
    quantity = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('1.00'),
        verbose_name="Shtat birligi soni"
    )
    salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="Oklad (so'm)"
    )
    bonus = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        verbose_name="Ustama / Qo'shimcha to'lov (so'm)"
    )
    approved_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Tasdiqlangan sana"
    )
    approved_order_number = models.CharField(
        max_length=50,
        blank=True,
        verbose_name="Tasdiqlagan buyruq raqami"
    )
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")

    class Meta:
        verbose_name = "Shtat birligi"
        verbose_name_plural = "Shtat birliklari"
        ordering = ['department', 'position']

    def __str__(self):
        return f"{self.department.name} - {self.position.title} ({self.quantity} birlik)"

    @property
    def filled_quantity(self) -> Decimal:
        """Band bo'lgan shtat birliklari (faol mehnat munosabatlari stavkalari yig'indisi)."""
        active_employments = self.employments.filter(status='ACTIVE', is_deleted=False)
        total = sum((emp.rate for emp in active_employments), Decimal('0.0'))
        return total

    @property
    def vacant_quantity(self) -> Decimal:
        """Bo'sh shtat birliklari soni."""
        vacant = self.quantity - self.filled_quantity
        return max(Decimal('0.0'), vacant)

    @property
    def effective_salary(self) -> Decimal:
        """Shtat birligi oklad; yozilmagan (0) bo'lsa — lavozimning boshlang'ich okladi."""
        return self.salary if self.salary and self.salary > 0 else self.position.base_salary

    def ensure_capacity(self, rate) -> Decimal:
        """Shtat birligida `rate` stavkaga bo'sh o'rin yetmasa, shtat sonini kerakli miqdorga oshiradi
        (kadrlar xodimi istalgan lavozimga qabul qila olishi uchun). Oshirilgan miqdorni qaytaradi."""
        need = Decimal(str(rate)) - self.vacant_quantity
        if need > 0:
            self.quantity = self.quantity + need
            self.save(update_fields=['quantity'])
            return need
        return Decimal('0')

    @property
    def has_vacancy(self) -> bool:
        """Bo'sh o'rin mavjudligini tekshirish."""
        return self.vacant_quantity > Decimal('0.0')

    @property
    def total_monthly_fund(self) -> Decimal:
        """Jami oylik ish haqi fondi: (oklad + ustama) * shtat birligi."""
        return (self.salary + self.bonus) * self.quantity
