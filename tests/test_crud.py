"""Barcha ma'lumot turlari uchun qo'shish / tahrirlash / o'chirish sahifalari testi."""

import datetime
import tempfile
from decimal import Decimal

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import DocumentTemplate
from apps.employees.models import Employee, Employment
from apps.orders.models import Order, Contract, JobDescription
from apps.structure.models import Department, Position, StaffUnit


class CrudBase(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        ov = override_settings(MEDIA_ROOT=self._tmp.name)
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(self._tmp.cleanup)
        self.admin = User.objects.create_user(username='crud_admin', password='TestPassword123!', role='ADMIN')
        self.client.login(username='crud_admin', password='TestPassword123!')
        self.dept = Department.objects.create(name='Sex', short_name='S')
        self.pos = Position.objects.create(department=self.dept, title='Yukchi')
        self.unit = StaffUnit.objects.create(department=self.dept, position=self.pos, quantity=Decimal('2'), salary=Decimal('0'))
        self.emp = Employee.objects.create(
            first_name='Ali', last_name='Valiyev', birth_date=datetime.date(1990, 1, 1),
            passport_series_number='AA1234567', pinfl='12345678901234', address_residential='x', phone='x',
            hire_date=datetime.date(2025, 7, 1))
        self.employment = Employment.objects.create(
            employee=self.emp, department=self.dept, position=self.pos, staff_unit=self.unit,
            salary=Decimal('0'), rate=Decimal('1'), start_date=datetime.date(2025, 7, 1))
        self.contract = Contract.objects.create(
            contract_number='1/2025', contract_date=datetime.date(2025, 7, 1), employee=self.emp,
            employment=self.employment, contract_type='INDEFINITE', salary=Decimal('0'))
        self.order = Order.objects.create(
            order_type='HIRE', order_number='5', order_date=datetime.date(2025, 7, 1), employee=self.emp,
            basis='x', status='APPROVED')
        self.jd = JobDescription.objects.create(position=self.pos, employee=self.emp, employment=self.employment)


class PagesOpenTests(CrudBase):
    def test_all_form_and_delete_pages_open(self):
        urls = [
            reverse('employee_create'), reverse('employee_update', args=[self.emp.pk]),
            reverse('employee_delete', args=[self.emp.pk]),
            reverse('employment_create', args=[self.emp.pk]), reverse('employment_update', args=[self.employment.pk]),
            reverse('employment_delete', args=[self.employment.pk]),
            reverse('order_create'), reverse('order_update', args=[self.order.pk]), reverse('order_delete', args=[self.order.pk]),
            reverse('contract_create'), reverse('contract_update', args=[self.contract.pk]), reverse('contract_delete', args=[self.contract.pk]),
            reverse('job_description_create'), reverse('job_description_update', args=[self.jd.pk]), reverse('job_description_delete', args=[self.jd.pk]),
            reverse('user_update', args=[self.admin.pk]),
            # ro'yxat va tafsilot sahifalari (yangi tugmalar bilan)
            reverse('employee_list'), reverse('employee_detail', args=[self.emp.pk]), reverse('order_list'),
            reverse('order_detail', args=[self.order.pk]), reverse('contract_list'), reverse('contract_detail', args=[self.contract.pk]),
            reverse('job_description_list'), reverse('job_description_detail', args=[self.jd.pk]),
            reverse('users_list'), reverse('template_list'),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class EmployeeCrudTests(CrudBase):
    def test_create_employee_without_passport_and_pinfl(self):
        r = self.client.post(reverse('employee_create'), {
            'first_name': 'Sobir', 'last_name': 'Karimov', 'gender': 'MALE', 'nationality': "O'zbek",
            'citizenship': "O'zbekiston Respublikasi", 'education': 'OTHER', 'marital_status': 'SINGLE',
            'status': 'DISMISSED', 'hire_date': '2025-05-12', 'dismissal_date': '2026-02-02', 'children_count': 0,
        })
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['form'].errors)
        e = Employee.objects.get(last_name='Karimov')
        self.assertTrue(e.tabel_number.startswith('TAB-'))
        self.assertIsNone(e.birth_date)

    def test_update_employee_keeps_working_with_missing_data(self):
        self.emp.pinfl = ''
        self.emp.birth_date = None
        super(Employee, self.emp).save()
        r = self.client.post(reverse('employee_update', args=[self.emp.pk]), {
            'first_name': 'Ali', 'last_name': 'Valiyev', 'gender': 'MALE', 'nationality': "O'zbek",
            'citizenship': "O'zbekiston Respublikasi", 'education': 'OTHER', 'marital_status': 'SINGLE',
            'status': 'ACTIVE', 'hire_date': '2025-07-01', 'phone': '+998901112233', 'children_count': 0,
            'passport_series_number': 'AA1234567', 'address_residential': 'Toshkent',
        })
        self.assertEqual(r.status_code, 302)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.phone, '+998901112233')

    def test_invalid_pinfl_is_rejected(self):
        r = self.client.post(reverse('employee_update', args=[self.emp.pk]), {
            'first_name': 'Ali', 'last_name': 'Valiyev', 'gender': 'MALE', 'nationality': "O'zbek",
            'citizenship': "O'zbekiston Respublikasi", 'education': 'OTHER', 'marital_status': 'SINGLE',
            'status': 'ACTIVE', 'hire_date': '2025-07-01', 'pinfl': '123', 'children_count': 0,
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn('pinfl', r.context['form'].errors)

    def test_delete_employee_archives_related_records(self):
        self.client.post(reverse('employee_delete', args=[self.emp.pk]))
        self.assertFalse(Employee.objects.filter(pk=self.emp.pk).exists())
        self.assertTrue(Employee.all_objects.filter(pk=self.emp.pk, is_deleted=True).exists())
        for model in (Employment, Contract, JobDescription, Order):
            self.assertFalse(model.objects.filter(pk__in=model.all_objects.filter(employee=self.emp).values('pk')).exists(), model)


class EmploymentCrudTests(CrudBase):
    def test_create_update_delete(self):
        r = self.client.post(reverse('employment_create', args=[self.emp.pk]), {
            'staff_unit': self.unit.pk, 'salary': '3000000', 'rate': '0.50', 'contract_type': 'PART_TIME',
            'start_date': '2026-01-01', 'probation_period': 0, 'work_schedule': '5 kun', 'status': 'ACTIVE'})
        self.assertEqual(r.status_code, 302)
        new = Employment.objects.get(salary=Decimal('3000000'))
        self.assertEqual((new.position, new.department), (self.pos, self.dept))
        self.client.post(reverse('employment_update', args=[new.pk]), {
            'staff_unit': self.unit.pk, 'salary': '4000000', 'rate': '0.50', 'contract_type': 'PART_TIME',
            'start_date': '2026-01-01', 'probation_period': 0, 'work_schedule': '5 kun', 'status': 'TERMINATED'})
        new.refresh_from_db()
        self.assertEqual((new.salary, new.status), (Decimal('4000000.00'), 'TERMINATED'))
        self.client.post(reverse('employment_delete', args=[new.pk]))
        self.assertFalse(Employment.objects.filter(pk=new.pk).exists())


class OrderContractCrudTests(CrudBase):
    def test_order_create_update_delete_has_no_side_effects(self):
        r = self.client.post(reverse('order_create'), {
            'order_type': 'DISMISSAL', 'order_number': '10', 'order_date': '2026-02-02', 'end_date': '2026-02-02',
            'employee': self.emp.pk, 'basis': 'ariza', 'status': 'APPROVED'})
        self.assertEqual(r.status_code, 302)
        o = Order.objects.get(order_type='DISMISSAL')
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.status, 'ACTIVE')          # qo'lda kiritish xodim holatini o'zgartirmaydi
        self.client.post(reverse('order_update', args=[o.pk]), {
            'order_type': 'DISMISSAL', 'order_number': '11', 'order_date': '2026-02-02', 'employee': self.emp.pk,
            'basis': 'ariza', 'status': 'APPROVED'})
        o.refresh_from_db()
        self.assertEqual(o.order_number, '11')
        self.client.post(reverse('order_delete', args=[o.pk]))
        self.assertFalse(Order.objects.filter(pk=o.pk).exists())

    def test_contract_update_and_delete(self):
        self.client.post(reverse('contract_update', args=[self.contract.pk]), {
            'contract_number': '9/2025', 'contract_date': '2025-07-01', 'employee': self.emp.pk,
            'employment': self.employment.pk, 'contract_type': 'INDEFINITE', 'probation_months': 1,
            'salary': '0', 'working_hours': 'smenali', 'vacation_days': 21})
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.contract_number, '9/2025')
        self.client.post(reverse('contract_delete', args=[self.contract.pk]))
        self.assertFalse(Contract.objects.filter(pk=self.contract.pk).exists())

    def test_job_description_delete(self):
        self.client.post(reverse('job_description_delete', args=[self.jd.pk]))
        self.assertFalse(JobDescription.objects.filter(pk=self.jd.pk).exists())


class TemplateAndUserCrudTests(CrudBase):
    def _tmpl(self, name, ttype='OTHER', position=None, active=True):
        t = DocumentTemplate(template_type=ttype, name=name, position=position, is_active=active)
        t.file.save('t.docx', ContentFile(b'x'), save=True)
        return t

    def test_other_templates_are_listed(self):
        self._tmpl('Moddiy javobgarlik shartnomasi')
        self.assertContains(self.client.get(reverse('template_list')), 'Moddiy javobgarlik shartnomasi')

    def test_template_update_activates_and_deactivates_others(self):
        a = self._tmpl('A', 'JOB_DESCRIPTION', self.pos, True)
        b = self._tmpl('B', 'JOB_DESCRIPTION', self.pos, False)
        r = self.client.post(reverse('template_update', args=[b.pk]), {
            'name': 'B', 'template_type': 'JOB_DESCRIPTION', 'position': self.pos.pk, 'version': 2,
            'is_active': 'on', 'description': ''})
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['form'].errors)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertTrue(b.is_active)
        self.assertFalse(a.is_active)

    def test_template_delete(self):
        t = self._tmpl('X')
        self.client.post(reverse('template_delete', args=[t.pk]))
        self.assertFalse(DocumentTemplate.objects.filter(pk=t.pk).exists())

    def test_user_update_password_and_guards(self):
        hr = User.objects.create_user(username='hr1', password='OldPassword123!', role='HR')
        r = self.client.post(reverse('user_update', args=[hr.pk]), {
            'username': 'hr1', 'first_name': 'Hr', 'last_name': 'Xodim', 'role': 'HR', 'is_active': 'on',
            'new_password': 'NewStrongPass456!'})
        self.assertEqual(r.status_code, 302)
        hr.refresh_from_db()
        self.assertTrue(hr.check_password('NewStrongPass456!'))
        # o'zini o'chira olmaydi / oxirgi adminni o'chirib bo'lmaydi
        self.client.post(reverse('user_delete', args=[self.admin.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        # boshqa foydalanuvchini o'chirish
        self.client.post(reverse('user_delete', args=[hr.pk]))
        self.assertFalse(User.objects.filter(pk=hr.pk).exists())

    def test_hr_cannot_manage_users_or_demote_self(self):
        hr = User.objects.create_user(username='hr2', password='TestPassword123!', role='HR')
        self.client.logout(); self.client.login(username='hr2', password='TestPassword123!')
        self.assertNotEqual(self.client.get(reverse('user_update', args=[self.admin.pk])).status_code, 200)
