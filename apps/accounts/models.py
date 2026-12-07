"""Foydalanuvchilar va rollar modeli."""

from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    """Kengaytirilgan foydalanuvchi modeli."""
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Tizim administratori'
        HR = 'HR', 'Kadrlar bo\'limi xodimi'
        DIRECTOR = 'DIRECTOR', 'Rahbar (faqat ko\'rish va tasdiqlash)'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.HR,
        verbose_name="Tizimdagi roli"
    )
    phone = models.CharField(max_length=20, blank=True, verbose_name="Telefon raqami")
    department_name = models.CharField(max_length=150, blank=True, verbose_name="Bo'lim/Lavozim")

    class Meta:
        verbose_name = "Foydalanuvchi"
        verbose_name_plural = "Foydalanuvchilar"
        ordering = ['username']

    def __str__(self):
        full_name = self.get_full_name()
        return f"{full_name} ({self.get_role_display()})" if full_name else f"{self.username} ({self.get_role_display()})"

    @property
    def is_admin_role(self) -> bool:
        return self.is_superuser or self.role == self.Role.ADMIN

    @property
    def is_hr_role(self) -> bool:
        return self.is_superuser or self.role in [self.Role.ADMIN, self.Role.HR]

    @property
    def is_director_role(self) -> bool:
        return self.role == self.Role.DIRECTOR

    @property
    def can_edit(self) -> bool:
        """Kiritish va tahrirlash ruxsati (Admin va HR)."""
        return self.is_superuser or self.role in [self.Role.ADMIN, self.Role.HR]

    @property
    def can_approve(self) -> bool:
        """Buyruqlarni tasdiqlash ruxsati (Admin va Rahbar)."""
        return self.is_superuser or self.role in [self.Role.ADMIN, self.Role.DIRECTOR]

    @property
    def can_view_sensitive_data(self) -> bool:
        """Pasport va JShShIR kabi maxfiy ma'lumotlarni ko'rish ruxsati."""
        return self.is_superuser or self.role in [self.Role.ADMIN, self.Role.HR]
