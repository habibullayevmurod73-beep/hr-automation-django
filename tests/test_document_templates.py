"""Hujjat shablonlari sahifasi (/hujjat-shablonlari/) va lavozimga xos shablon
yuklash bo'yicha regression testlar."""

import io
import docx
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from apps.structure.models import Department, Position
from apps.core.models import DocumentTemplate

User = get_user_model()


def _fake_docx_bytes():
    """Haqiqiy ochiladigan, bo'sh .docx fayl bytes'ini yaratadi (_is_valid_docx testidan o'tishi uchun)."""
    doc = docx.Document()
    doc.add_paragraph("Test shablon")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


class TemplateListPageTestCase(TestCase):
    """Sahifaning o'zi xatosiz (200) ochilishini tekshiradi (avvalgi TemplateSyntaxError'ga qarshi)."""

    def setUp(self):
        self.user = User.objects.create_user(username='admin_test', password='TestPass123!', role='ADMIN')
        self.client.force_login(self.user)

    def test_template_list_page_loads(self):
        response = self.client.get(reverse('template_list'))
        self.assertEqual(response.status_code, 200)
        # Qo'llanma bo'limidagi literal {{ }} to'g'ri chiqishi kerak (templatetag orqali)
        self.assertContains(response, "{{ employee_full_name }}")


class ContractTemplatePerPositionTestCase(TestCase):
    """Mehnat shartnomasi shablonini muayyan lavozimga biriktirib yuklash mumkinligini tekshiradi."""

    def setUp(self):
        self.user = User.objects.create_user(username='hr_test', password='TestPass123!', role='HR')
        self.client.force_login(self.user)
        self.dept = Department.objects.create(name="IT bo'limi")
        self.pos = Position.objects.create(department=self.dept, title="Dasturchi", base_salary=Decimal('9000000'))

    def test_contract_template_saves_with_position(self):
        file = SimpleUploadedFile(
            'shartnoma_dasturchi.docx',
            _fake_docx_bytes(),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )
        response = self.client.post(reverse('template_list'), {
            'name': 'Dasturchi uchun shartnoma',
            'template_type': 'CONTRACT',
            'position': self.pos.pk,
            'description': '',
            'file': file,
        })
        self.assertEqual(response.status_code, 302)

        tmpl = DocumentTemplate.objects.get(template_type='CONTRACT', name='Dasturchi uchun shartnoma')
        self.assertEqual(tmpl.position_id, self.pos.pk)


class SimilarPositionJobDescriptionTests(TestCase):
    """Yo'riqnomasi bo'lmagan lavozim o'xshash lavozim shablonidan foydalanadi (nomi almashtiriladi)."""

    def setUp(self):
        import docx, tempfile
        from django.core.files.base import ContentFile
        from django.test import override_settings
        from apps.structure.models import Department, Position
        from apps.core.models import DocumentTemplate
        self._tmp = tempfile.TemporaryDirectory()
        self._ov = override_settings(MEDIA_ROOT=self._tmp.name)
        self._ov.enable()
        self.addCleanup(self._ov.disable)
        self.addCleanup(self._tmp.cleanup)
        self.dept = Department.objects.create(name='Sex', short_name='S')
        self.src_pos = Position.objects.create(department=self.dept, title='Гофрироваль агрегат машинисти')
        self.dst_pos = Position.objects.create(department=self.dept, title='Кашировалчи')
        d = docx.Document()
        d.add_paragraph('GOFRO AGREGAT MASHINISTI LAVOZIM YO’RIQNOMASI')
        d.add_paragraph('Gofriroval agregat mashinisti bevosita sex boshlig’iga bo’ysunadi.')
        buf = io.BytesIO(); d.save(buf)
        self.tmpl = DocumentTemplate(template_type='JOB_DESCRIPTION', name='gof', position=self.src_pos, is_active=True)
        self.tmpl.file.save('gof.docx', ContentFile(buf.getvalue()), save=True)

    def test_translit_and_adapt_name(self):
        from apps.orders.services import translit_uz, _adapt_position_name
        import docx
        self.assertEqual(translit_uz('Кашировалчи'), 'Kashirovalchi')
        self.assertEqual(translit_uz("Таъмирловчи-чилангар"), "Ta'mirlovchi-chilangar")
        with self.tmpl.file.open('rb') as f:
            data = f.read()
        out = _adapt_position_name(data, 'Гофрироваль агрегат машинисти', 'Кашировалчи')
        text = '\n'.join(p.text for p in docx.Document(io.BytesIO(out)).paragraphs)
        self.assertIn('KASHIROVALCHI LAVOZIM', text)
        self.assertIn('Kashirovalchi bevosita', text)
        self.assertNotIn('agregat', text.lower())

    def test_resolve_prefers_own_then_chosen_pointer(self):
        from apps.orders.services import resolve_job_description_template
        self.assertEqual(resolve_job_description_template(self.src_pos), (self.tmpl, False))
        self.assertEqual(resolve_job_description_template(self.dst_pos), (None, False))
        self.dst_pos.job_description_template = self.tmpl
        self.dst_pos.save()
        self.assertEqual(resolve_job_description_template(self.dst_pos), (self.tmpl, True))

    def test_resolve_finds_similar_by_title(self):
        from apps.structure.models import Position
        from apps.orders.services import resolve_job_description_template
        other = Position.objects.create(department=self.dept, title='Гофрироваль агрегат ёрдамчиси')
        tmpl, borrowed = resolve_job_description_template(other)
        self.assertEqual((tmpl, borrowed), (self.tmpl, True))
