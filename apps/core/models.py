"""Asosiy modellar: SoftDelete, AuditLog va DocumentTemplate."""

import os
from django.db import models
from django.conf import settings
from django.utils import timezone

class SoftDeleteQuerySet(models.QuerySet):
    """Faqat o'chirilmagan (arxivlanmagan) yozuvlarni qaytaruvchi QuerySet."""
    def delete(self):
        return self.update(is_deleted=True, deleted_at=timezone.now())

    def hard_delete(self):
        return super().delete()

    def alive(self):
        return self.filter(is_deleted=False)

    def dead(self):
        return self.filter(is_deleted=True)

class SoftDeleteManager(models.Manager):
    """Soft delete qilingan yozuvlarni standart filtrlash menejeri."""
    def get_queryset(self):
        return SoftDeleteQuerySet(self.model, using=self._db).filter(is_deleted=False)

    def all_with_deleted(self):
        return SoftDeleteQuerySet(self.model, using=self._db)

    def deleted_only(self):
        return SoftDeleteQuerySet(self.model, using=self._db).filter(is_deleted=True)

class BaseModel(models.Model):
    """Barcha modellar uchun asosiy model: yaratilgan va tahrirlangan vaqtlar hamda soft delete."""
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Yaratilgan vaqti")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Yangilangan vaqti")
    is_deleted = models.BooleanField(default=False, db_index=True, verbose_name="Arxivlanganmi")
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name="Arxivlangan vaqti")

    objects = SoftDeleteManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False):
        """Haqiqiy o'chirish o'rniga arxivlash."""
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_deleted', 'deleted_at'])

    def restore(self):
        """Arxivdan qayta tiklash."""
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=['is_deleted', 'deleted_at'])

    def hard_delete(self):
        """Butunlay o'chirish (faqat alohida holatlarda)."""
        super().delete()

class AuditLog(models.Model):
    """Tizimdagi har bir o'zgarishning audit jurnali."""
    ACTION_CHOICES = [
        ('CREATE', 'Yaratildi'),
        ('UPDATE', 'Tahrirlandi'),
        ('DELETE', 'Arxivlandi'),
        ('RESTORE', 'Qayta tiklandi'),
        ('APPROVE', 'Tasdiqlandi'),
        ('CANCEL', 'Bekor qilindi'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
        verbose_name="Foydalanuvchi"
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, verbose_name="Amal turi")
    model_name = models.CharField(max_length=100, verbose_name="Model nomi")
    object_id = models.CharField(max_length=100, verbose_name="Obyekt ID si")
    object_repr = models.CharField(max_length=255, blank=True, verbose_name="Obyekt nomi")
    changes = models.JSONField(default=dict, blank=True, verbose_name="O'zgarishlar (eski va yangi)")
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="IP manzil")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="Sana va vaqt")

    class Meta:
        verbose_name = "Audit yozuvi"
        verbose_name_plural = "Audit jurnali"
        ordering = ['-created_at']

    def __str__(self):
        user_name = self.user.username if self.user else "Tizim"
        return f"{self.created_at.strftime('%Y-%m-%d %H:%M')} | {user_name} | {self.get_action_display()} | {self.model_name} #{self.object_id}"

class DocumentTemplate(BaseModel):
    """Hujjatlar (.docx) shablonlari reyestri va versiyalash."""
    TEMPLATE_TYPES = [
        ('HIRE_ORDER', 'Ishga qabul qilish buyrug\'i'),
        ('DISMISSAL_ORDER', 'Ishdan bo\'shatish buyrug\'i'),
        ('TRANSFER_ORDER', 'Boshqa lavozimga o\'tkazish buyrug\'i'),
        ('LEAVE_ORDER', 'Mehnat ta\'tili buyrug\'i'),
        ('TRIP_ORDER', 'Xizmat safari buyrug\'i'),
        ('BONUS_ORDER', 'Rag\'batlantirish buyrug\'i'),
        ('DISCIPLINARY_ORDER', 'Intizomiy jazo buyrug\'i'),
        ('SALARY_ORDER', 'Ish haqini o\'zgartirish buyrug\'i'),
        ('CONTRACT', 'Mehnat shartnomasi'),
        ('JOB_DESCRIPTION', 'Lavozim yo\'riqnomasi'),
        ('STAFF_SCHEDULE', 'Shtat jadvali'),
        ('OTHER', 'Boshqa hujjat'),
    ]

    name = models.CharField(max_length=255, verbose_name="Shablon nomi")
    template_type = models.CharField(max_length=50, choices=TEMPLATE_TYPES, db_index=True, verbose_name="Hujjat turi")
    position = models.ForeignKey(
        'structure.Position',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='templates',
        verbose_name="Tegishli lavozim (yo'riqnoma yoki maxsus shartnoma uchun)",
        help_text="Agar shablon muayyan lavozimga xos bo'lsa (lavozim yo'riqnomasi yoki maxsus shartnoma), lavozimni tanlang"
    )
    file = models.FileField(upload_to='templates/', verbose_name=".docx fayl")
    version = models.PositiveIntegerField(default=1, verbose_name="Versiya")
    is_active = models.BooleanField(default=True, verbose_name="Faolmi")
    description = models.TextField(blank=True, verbose_name="Izoh / Tavsif")

    class Meta:
        verbose_name = "Hujjat shabloni"
        verbose_name_plural = "Hujjat shablonlari"
        ordering = ['template_type', '-version']

    def __str__(self):
        return f"{self.name} (v{self.version}) - {self.get_template_type_display()}"


class CompanySettings(BaseModel):
    """Korxona rekvizitlari va tizim sozlamalari (Yagona sozlamalar yozuvi)."""
    org_name = models.CharField(
        max_length=255,
        default='"NAMUNA KORXONA" МЧЖ',
        verbose_name="Tashkilot rasmiy nomi"
    )
    org_leader_title = models.CharField(
        max_length=100,
        default="Директор",
        verbose_name="Rahbar lavozimi"
    )
    leader_full_name = models.CharField(
        max_length=255,
        default="A’ZAMOV BOXODIR ABDUSALOMOVICH",
        verbose_name="Rahbar to'liq F.I.O (shartnomalar uchun)"
    )
    leader_short_name = models.CharField(
        max_length=100,
        default="A’zamov B.A.",
        verbose_name="Rahbar qisqa F.I.O (buyruqlar uchun)"
    )
    logo = models.ImageField(
        upload_to='company/',
        null=True, blank=True,
        verbose_name="Tashkilot logotipi",
        help_text="Hujjatlar sarlavhasida va sayt menyusida ko'rsatiladi"
    )
    deputy_leader_title = models.CharField(
        max_length=100,
        blank=True, default="",
        verbose_name="O'rinbosar rahbar lavozimi",
        help_text="Masalan: Direktor o'rinbosari (ixtiyoriy — o'z shablonlaringizda ishlatishingiz uchun)"
    )
    deputy_leader_full_name = models.CharField(
        max_length=255,
        blank=True, default="",
        verbose_name="O'rinbosar rahbar to'liq F.I.O"
    )
    deputy_leader_short_name = models.CharField(
        max_length=100,
        blank=True, default="",
        verbose_name="O'rinbosar rahbar qisqa F.I.O"
    )
    address = models.TextField(
        default="Тошкент шаҳар, Янги ҳаёт тумани, Чарогон МФЙ, Дўстлик 2 даҳаси, 35-А-уй",
        verbose_name="Tashkilot yuridik manzili"
    )
    city = models.CharField(
        max_length=100,
        default="Тошкент шаҳри",
        verbose_name="Shahar"
    )
    phone = models.CharField(
        max_length=50,
        blank=True,
        default="",
        verbose_name="Telefon raqami"
    )
    inn = models.CharField(
        max_length=30,
        blank=True,
        default="",
        verbose_name="STIR (INN)"
    )
    default_working_hours = models.CharField(
        max_length=100,
        default="сменалик",
        verbose_name="Standart ish vaqti rejimi"
    )
    default_vacation_days = models.PositiveSmallIntegerField(
        default=21,
        verbose_name="Standart yillik ta'til kunlari"
    )
    document_script = models.CharField(
        max_length=10,
        choices=[('LATIN', "O'zbek tili — lotin yozuvi"), ('CYRILLIC', "Ўзбек тили — кирилл ёзуви")],
        default='LATIN',
        verbose_name="Tizim va hujjatlar yozuvi",
        help_text="Web sahifalar, buyruq, shartnoma, yo'riqnoma, shtat jadvali va Excel hisobotlari shu yozuvda chiqadi"
    )
    default_probation_months = models.PositiveSmallIntegerField(
        default=3,
        verbose_name="Standart sinov muddati (oy)",
        help_text="Yangi xodim ishga qabul qilinganda avtomatik qo'yiladigan sinov muddati"
    )
    order_start_number = models.PositiveIntegerField(
        default=1,
        verbose_name="Buyruq raqami boshlanishi",
        help_text="Joriy yilda buyruq raqamlash shu raqamdan boshlanadi (masalan 5 → № 5)"
    )
    contract_start_number = models.PositiveIntegerField(
        default=1,
        verbose_name="Shartnoma raqami boshlanishi",
        help_text="Joriy yilda mehnat shartnomalari raqamlash shu raqamdan boshlanadi (masalan 5 → 05/2026)"
    )
    numbering_year = models.PositiveSmallIntegerField(
        default=0,
        help_text="Boshlanish raqamlari qaysi yil uchun belgilanganini bildiradi (yangi yilda raqamlash 1 dan boshlanadi)"
    )
    next_registry_number = models.PositiveIntegerField(
        default=1,
        verbose_name="Keyingi Ro'yxat raqami",
        help_text="Yangi ishga qabul qilinadigan xodimga beriladigan navbatdagi Ro'yxat nomeri"
    )

    class Meta:
        verbose_name = "Tashkilot sozlamalari"
        verbose_name_plural = "Tashkilot sozlamalari"

    def __str__(self):
        return f"{self.org_name} - Sozlamalari"

    def start_number_for(self, field: str, year: int) -> int:
        """Boshlanish raqami faqat u belgilangan yil uchun amal qiladi; boshqa yilda 1."""
        return getattr(self, field) if self.numbering_year == year else 1

    @classmethod
    def get_settings(cls):
        """Doim faol sozlama obyektini qaytaradi (yo'q bo'lsa yaratadi)."""
        obj, _ = cls.objects.get_or_create(id=1)
        return obj
