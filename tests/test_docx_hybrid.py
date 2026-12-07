"""Universal Hybrid Docx Renderer va Namunaviy Shablonlar bo'yicha testlar."""

import io
from decimal import Decimal
import docx
from django.test import TestCase, Client
from django.utils import timezone
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile

from apps.employees.models import Employee, Employment
from apps.structure.models import Department, Position, StaffUnit
from apps.orders.models import Order, Contract, JobDescription
from apps.core.models import DocumentTemplate
from apps.orders.services import (
    generate_order_docx,
    generate_contract_docx,
    generate_job_description_docx,
    generate_sample_template_docx,
    render_docx_hybrid,
    get_order_context,
)

User = get_user_model()


class HybridDocxRendererTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_superuser(
            username='admin_test',
            password='testpassword123',
            email='admin@test.uz'
        )
        self.dept = Department.objects.create(name="Ishlab chiqarish", short_name="Sex")
        self.pos = Position.objects.create(department=self.dept, title="Usta", base_salary=Decimal('6000000'))
        self.staff_unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('1.0'), salary=Decimal('6000000'))
        
        self.emp = Employee.objects.create(
            first_name="Sanjar",
            last_name="Karimov",
            middle_name="Akromovich",
            gender="MALE",
            birth_date="1992-05-15",
            passport_series_number="AB9876543",
            pinfl="31505921234567",
            phone="+998931234567",
            address_residential="Toshkent sh., Yangi hayot",
            hire_date=timezone.now().date(),
            status="ACTIVE"
        )
        self.employment = Employment.objects.create(
            employee=self.emp,
            department=self.dept,
            position=self.pos,
            staff_unit=self.staff_unit,
            start_date=timezone.now().date(),
            salary=Decimal('6000000'),
            rate=Decimal('1.0'),
            status="ACTIVE"
        )
        self.order = Order.objects.create(
            order_type="HIRE",
            order_number="45-K",
            order_date=timezone.now().date(),
            employee=self.emp,
            basis="Ariza va mehnat shartnomasi",
            extra_data={"salary": 6000000, "content": "Karimov Sanjar Akromovich usta lavozimiga ishga qabul qilinsin."}
        )
        self.contract = Contract.objects.create(
            employee=self.emp,
            employment=self.employment,
            contract_number="45/26",
            contract_date=timezone.now().date(),
            contract_type="INDEFINITE",
            probation_months=1,
            salary=Decimal('6000000'),
            working_hours="To'liq ish kuni",
            vacation_days=21
        )
        self.job_desc = JobDescription.objects.create(
            position=self.pos,
            employee=self.emp,
            employment=self.employment
        )

    def test_sample_template_generation(self):
        """Barcha turdagi namunaviy .docx shablonlar xatosiz yaratilishini tekshirish."""
        types = [
            'HIRE_ORDER', 'DISMISSAL_ORDER', 'TRANSFER_ORDER',
            'LEAVE_ORDER', 'TRIP_ORDER', 'BONUS_ORDER',
            'DISCIPLINARY_ORDER', 'SALARY_ORDER',
            'CONTRACT', 'JOB_DESCRIPTION'
        ]
        for t in types:
            file_bytes, filename = generate_sample_template_docx(t)
            self.assertIsNotNone(file_bytes, f"Fayl yaratilmadi: {t}")
            self.assertTrue(len(file_bytes) > 2000, f"Fayl juda kichik: {t}")
            self.assertTrue(filename.endswith('.docx'), f"Noto'g'ri kengaytma: {filename}")

            # Fayl haqiqiy docx ekanligini tekshirish
            doc = docx.Document(io.BytesIO(file_bytes))
            text = '\n'.join([p.text for p in doc.paragraphs])
            # Shablon o'zgaruvchilarga ega ekanligini tekshirish
            self.assertTrue('{{' in text or any('{{' in c.text for tbl in doc.tables for row in tbl.rows for c in row.cells))

    def test_download_sample_template_view(self):
        """Namunaviy shablonni HTTP orqali yuklab olish endpointini tekshirish."""
        self.client.force_login(self.user)
        url = reverse('download_sample_template', kwargs={'template_type': 'HIRE_ORDER'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        self.assertTrue('attachment' in response['Content-Disposition'])

    def test_hybrid_render_with_custom_template(self):
        """Foydalanuvchi yuklagan shablonda ism va sana almashtirilishini tekshirish."""
        # 1. Sinov shabloni yaratish (ichida {{ employee_full_name }} va [F.I.O] va [Sana] mavjud)
        test_doc = docx.Document()
        test_doc.add_paragraph("TEST BUYRUQ")
        test_doc.add_paragraph("F.I.O: {{ employee_full_name }}")
        test_doc.add_paragraph("Lavozim: {{ position }}")
        test_doc.add_paragraph("Oddiy placeholder: [F.I.O]")
        test_doc.add_paragraph("Sana: [Sana]")
        
        doc_io = io.BytesIO()
        test_doc.save(doc_io)
        doc_io.seek(0)

        # 2. Shablonni bazaga qo'shish
        tmpl = DocumentTemplate.objects.create(
            name="Maxsus Ishga Qabul Shablon",
            template_type="HIRE_ORDER",
            file=ContentFile(doc_io.getvalue(), name="test_hire.docx"),
            is_active=True
        )

        # 3. Buyruq docx generatsiya qilish
        url = generate_order_docx(self.order)
        self.order.refresh_from_db()
        self.assertTrue(bool(self.order.generated_docx))

        # 4. Natijaviy docx ni o'qib, o'zgaruvchilar haqiqatdan almashganini tekshirish
        res_doc = docx.Document(self.order.generated_docx.path)
        full_text = '\n'.join([p.text for p in res_doc.paragraphs])
        
        # Karimov Sanjar Akromovich nomi tushgan bo'lishi kerak!
        self.assertIn("Karimov Sanjar Akromovich", full_text)
        # Usta lavozimi tushgan bo'lishi kerak!
        self.assertIn("Usta", full_text)
        # Placeholder lar tozalangan bo'lishi kerak
        self.assertNotIn("{{ employee_full_name }}", full_text)
        self.assertNotIn("[F.I.O]", full_text)

    def test_generate_contract_docx(self):
        """Mehnat shartnomasi xatosiz generatsiya qilinishini tekshirish."""
        url = generate_contract_docx(self.contract)
        self.contract.refresh_from_db()
        self.assertTrue(bool(self.contract.generated_docx))
        doc = docx.Document(self.contract.generated_docx.path)
        text = '\n'.join([p.text for p in doc.paragraphs])
        # Standart shartnoma blankasida xodim F.I.O bosh harflar bilan chiqadi (rasmiy namunaga mos)
        self.assertIn("KARIMOV SANJAR AKROMOVICH", text)

    def test_contract_docx_matches_reference_format(self):
        """Foydalanuvchi taqdim etgan real shartnoma namunasi bilan solishtirilganda
        topilgan aniq bug'lar tuzatilganini tekshiradi: qo'shtirnoq ikki marta
        chiqmasligi, muddat va sananing to'liq kirillcha/raqamli bo'lishi."""
        from django.core.cache import cache
        from apps.core.models import CompanySettings
        _cs = CompanySettings.get_settings()
        _cs.document_script = 'CYRILLIC'      # shartnoma matni kirillda tekshiriladi
        _cs.save()
        cache.clear()
        self.addCleanup(cache.clear)
        generate_contract_docx(self.contract)
        self.contract.refresh_from_db()
        doc = docx.Document(self.contract.generated_docx.path)
        text = '\n'.join([p.text for p in doc.paragraphs])

        # 1. Tashkilot nomi ikki marta qo'shtirnoqqa o'ralmasligi kerak (""..."" bo'lmasligi)
        self.assertNotIn('""', text)

        # 2. Shartnoma muddati butunlay kirillcha bo'lishi kerak (lotincha "Noma'lum" emas)
        self.assertIn("номуайян муддатга", text)
        self.assertNotIn("Noma'lum muddatga", text)

        # 3. Sana faqat bir marta "йил" so'zi bilan, raqamli formatda chiqishi kerak
        self.assertNotIn("-yil", text)
        self.assertNotIn("йил йил", text)

    def test_generate_job_description_docx(self):
        """Lavozim yo'riqnomasi xatosiz generatsiya qilinishini tekshirish."""
        url = generate_job_description_docx(self.job_desc)
        self.job_desc.refresh_from_db()
        self.assertTrue(bool(self.job_desc.generated_docx))
        doc = docx.Document(self.job_desc.generated_docx.path)
        text = '\n'.join([p.text for p in doc.paragraphs])
        self.assertIn("USTA", text)
