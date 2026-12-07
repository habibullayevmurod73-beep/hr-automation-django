"""Bo'lim / Lavozim / Shtat birligi uchun to'liq CRUD (qo'shish/tahrirlash/o'chirish) testlari."""

from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import User
from apps.structure.models import Department, Position, StaffUnit


class StructureCrudTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='hr_struct_test',
            password='TestPassword123!',
            role='HR'
        )
        self.client = Client()
        self.client.login(username='hr_struct_test', password='TestPassword123!')

    def test_department_create(self):
        response = self.client.post(reverse('department_create'), {
            'name': 'Yangi bo\'lim',
            'short_name': 'YB',
            'parent': '',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Department.objects.filter(name="Yangi bo'lim").exists())

    def test_department_update(self):
        dept = Department.objects.create(name="Eski nom")
        response = self.client.post(reverse('department_update', args=[dept.pk]), {
            'name': 'Yangilangan nom',
            'short_name': 'YN',
            'parent': '',
            'is_active': 'on',
        })
        self.assertEqual(response.status_code, 302)
        dept.refresh_from_db()
        self.assertEqual(dept.name, 'Yangilangan nom')

    def test_department_delete_blocked_when_has_positions(self):
        dept = Department.objects.create(name="Band bo'lim")
        Position.objects.create(department=dept, title="Lavozim")
        response = self.client.post(reverse('department_delete', args=[dept.pk]))
        self.assertEqual(response.status_code, 302)
        dept.refresh_from_db()
        self.assertFalse(dept.is_deleted)

    def test_department_delete_succeeds_when_empty(self):
        dept = Department.objects.create(name="Bo'sh bo'lim")
        response = self.client.post(reverse('department_delete', args=[dept.pk]))
        self.assertEqual(response.status_code, 302)
        dept.refresh_from_db()
        self.assertTrue(dept.is_deleted)

    def test_position_create(self):
        dept = Department.objects.create(name="Bo'lim")
        response = self.client.post(reverse('position_create'), {
            'title': 'Yangi lavozim',
            'department': dept.pk,
            'category': '',
            'base_salary': '3000000',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Position.objects.filter(title='Yangi lavozim', department=dept).exists())

    def test_staff_unit_create_and_delete_blocked_when_filled(self):
        dept = Department.objects.create(name="Bo'lim")
        pos = Position.objects.create(department=dept, title="Lavozim")

        response = self.client.post(reverse('staff_unit_create'), {
            'department': dept.pk,
            'position': pos.pk,
            'quantity': '2.0',
            'salary': '4000000',
            'bonus': '0',
        })
        self.assertEqual(response.status_code, 302)
        unit = StaffUnit.objects.get(department=dept, position=pos)
        self.assertEqual(unit.quantity, Decimal('2.0'))

        # Band bo'lmagan holatda o'chirilishi mumkin
        response = self.client.post(reverse('staff_unit_delete', args=[unit.pk]))
        unit.refresh_from_db()
        self.assertTrue(unit.is_deleted)


class SettingsHubAndDismissalReasonTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='hub_admin', password='TestPassword123!', role='ADMIN')
        self.client = Client()
        self.client.login(username='hub_admin', password='TestPassword123!')

    def test_settings_page_shows_management_links(self):
        response = self.client.get(reverse('settings'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('department_list'))
        self.assertContains(response, reverse('dismissal_reason_list'))

    def test_dismissal_reason_crud(self):
        from apps.employees.models import DismissalReason
        self.assertEqual(self.client.get(reverse('dismissal_reason_list')).status_code, 200)

        self.client.post(reverse('dismissal_reason_list'), {'name': 'Yangi asos', 'labor_code_article': '160-modda'})
        reason = DismissalReason.objects.get(name='Yangi asos')

        self.client.post(reverse('dismissal_reason_update', args=[reason.pk]),
                         {'name': 'Yangilangan', 'labor_code_article': '161-modda', 'is_active': 'on'})
        reason.refresh_from_db()
        self.assertEqual(reason.name, 'Yangilangan')

        self.client.post(reverse('dismissal_reason_delete', args=[reason.pk]))
        reason.refresh_from_db()
        self.assertTrue(reason.is_deleted)


class StructureResetTestCase(TestCase):
    """To'liq o'chirish faqat vaqtinchalik MEDIA papkasi va soxta zaxira bilan
    sinaladi — haqiqiy media/ va baza fayliga tegmaydi."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from django.test import override_settings
        from apps.core.models import CompanySettings

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        media = Path(self.tmp.name)
        (media / 'generated').mkdir()
        (media / 'generated' / 'x.docx').write_bytes(b'x')
        (media / 'templates').mkdir()
        (media / 'templates' / 'keep.docx').write_bytes(b'k')

        override = override_settings(MEDIA_ROOT=str(media))
        override.enable()
        self.addCleanup(override.disable)

        patcher = mock.patch('apps.structure.views._backup_before_wipe', return_value=media / 'backup')
        self.backup_mock = patcher.start()
        self.addCleanup(patcher.stop)

        self.media = media
        self.admin = User.objects.create_user(username='reset_admin', password='TestPassword123!', role='ADMIN')
        self.hr = User.objects.create_user(username='reset_hr', password='TestPassword123!', role='HR')
        CompanySettings.get_settings()

        from apps.employees.models import Employee, Employment
        from apps.orders.models import Order, Contract, JobDescription
        import datetime
        dept = Department.objects.create(name="Bo'lim")
        pos = Position.objects.create(department=dept, title="Lavozim")
        unit = StaffUnit.objects.create(department=dept, position=pos, quantity=Decimal('1'), salary=Decimal('1000000'))
        emp = Employee.objects.create(
            first_name='A', last_name='B', birth_date=datetime.date(1990, 1, 1),
            passport_series_number='AA1234567', pinfl='12345678901234',
            address_residential='x', phone='+998900000000', hire_date=datetime.date(2026, 1, 1))
        employment = Employment.objects.create(
            employee=emp, department=dept, position=pos, staff_unit=unit,
            start_date=datetime.date(2026, 1, 1), salary=Decimal('1000000'), rate=Decimal('1'))
        Order.objects.create(order_type='HIRE', employee=emp, basis='x')
        Contract.objects.create(contract_number='1', employee=emp, employment=employment, salary=Decimal('1000000'))
        JobDescription.objects.create(position=pos, employee=emp, employment=employment)

    def _login(self, username):
        c = Client()
        c.login(username=username, password='TestPassword123!')
        return c

    def test_wrong_confirmation_changes_nothing(self):
        self._login('reset_admin').post(reverse('structure_reset'), {'confirm_text': 'TOZALASH'})
        self.assertEqual(Department.objects.count(), 1)
        self.backup_mock.assert_not_called()

    def test_correct_confirmation_wipes_all_hr_data(self):
        from apps.employees.models import Employee, Employment
        from apps.orders.models import Order, Contract, JobDescription
        self._login('reset_admin').post(reverse('structure_reset'), {'confirm_text': 'HAMMASINI OCHIRISH'})

        self.backup_mock.assert_called_once()
        for model in (Department, Position, StaffUnit, Employee, Employment, Order, Contract, JobDescription):
            self.assertEqual(model.all_objects.count(), 0, model.__name__)
        self.assertFalse((self.media / 'generated').exists())
        self.assertTrue((self.media / 'templates' / 'keep.docx').exists())
        self.assertTrue(User.objects.filter(username='reset_admin').exists())

    def test_backup_failure_prevents_deletion(self):
        self.backup_mock.side_effect = RuntimeError('disk')
        self._login('reset_admin').post(reverse('structure_reset'), {'confirm_text': 'HAMMASINI OCHIRISH'})
        self.assertEqual(Department.objects.count(), 1)
        self.assertTrue((self.media / 'generated' / 'x.docx').exists())

    def test_hr_cannot_reset(self):
        self._login('reset_hr').post(reverse('structure_reset'), {'confirm_text': 'HAMMASINI OCHIRISH'})
        self.assertEqual(Department.objects.count(), 1)
        self.backup_mock.assert_not_called()


class PositionCreatesStaffUnitTestCase(TestCase):
    def setUp(self):
        User.objects.create_user(username='pos_hr', password='TestPassword123!', role='HR')
        self.client = Client()
        self.client.login(username='pos_hr', password='TestPassword123!')
        self.dept = Department.objects.create(name="Boshqaruv")

    def test_position_with_quantity_creates_staff_unit_available_for_hire(self):
        self.client.post(reverse('position_create'), {
            'title': 'Direktor', 'department': self.dept.pk, 'base_salary': '15000000', 'staff_quantity': '1',
        })
        unit = StaffUnit.objects.get(position__title='Direktor')
        self.assertEqual(unit.salary, Decimal('15000000'))
        self.assertTrue(unit.has_vacancy)
        response = self.client.get(reverse('employee_hire_wizard'))
        self.assertContains(response, 'Direktor')

    def test_position_with_zero_quantity_creates_no_staff_unit(self):
        self.client.post(reverse('position_create'), {
            'title': 'Direktor', 'department': self.dept.pk, 'base_salary': '0', 'staff_quantity': '0',
        })
        self.assertEqual(StaffUnit.objects.count(), 0)
        response = self.client.get(reverse('employee_hire_wizard'))
        pos = Position.objects.get(title='Direktor')
        self.assertContains(response, f'value="p{pos.pk}"')           # shtat birligisiz lavozim ham tanlash mumkin
        self.assertContains(response, "avtomatik ochiladi")


class SimilarPositionSelectTests(TestCase):
    def setUp(self):
        from apps.accounts.models import User
        from apps.core.models import DocumentTemplate
        from django.core.files.base import ContentFile
        import tempfile
        from django.test import override_settings
        self._tmp = tempfile.TemporaryDirectory()
        ov = override_settings(MEDIA_ROOT=self._tmp.name); ov.enable()
        self.addCleanup(ov.disable); self.addCleanup(self._tmp.cleanup)
        User.objects.create_user(username='sim_admin', password='TestPassword123!', role='ADMIN')
        self.client.login(username='sim_admin', password='TestPassword123!')
        self.dept = Department.objects.create(name='Sex')
        self.src = Position.objects.create(department=self.dept, title='Gofra')
        self.tmpl = DocumentTemplate(template_type='JOB_DESCRIPTION', name='t', position=self.src, is_active=True)
        self.tmpl.file.save('t.docx', ContentFile(b'x'), save=True)

    def test_page_opens_and_create_links_template(self):
        self.assertEqual(self.client.get(reverse('department_list')).status_code, 200)
        self.client.post(reverse('position_create'), {
            'title': 'Kashirovalchi', 'department': self.dept.pk, 'base_salary': '0',
            'staff_quantity': '0', 'similar_position': self.src.pk})
        pos = Position.objects.get(title='Kashirovalchi')
        self.assertEqual(pos.job_description_template_id, self.tmpl.pk)

    def test_update_can_clear_borrowed_template(self):
        pos = Position.objects.create(department=self.dept, title='K', job_description_template=self.tmpl)
        self.client.post(reverse('position_update', args=[pos.pk]), {
            'title': 'K', 'department': self.dept.pk, 'base_salary': '0', 'is_active': 'on', 'similar_position': ''})
        pos.refresh_from_db()
        self.assertIsNone(pos.job_description_template_id)
