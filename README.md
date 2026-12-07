# HR Yordamchisi — HR Automation System (Django)

A web application that digitizes the HR department of a manufacturing company in Uzbekistan.
HR staff enter a new employee once, and the system creates the employee record, fills a slot in the
staffing table and generates every official document as a ready-to-print Word file.

🇺🇿 O'zbekcha qo'llanma: [README.uz.md](README.uz.md)

![Dashboard](docs/screenshots/HR_1_dashboard.png)

## Features

- **One-step hiring wizard** — produces the hiring order, a 12-clause employment contract, the job
  description and the T-2 personal card (.docx) in a single submit
- **Hybrid Word renderer** — works with Jinja-tagged templates *and* with plain filled-in sample
  documents (names, dates and salaries are found and replaced through a 100+ synonym map)
- **Staffing table** with live vacancy balance, export to Excel and Word
- **Employee database** with search, filters, Excel import/export
- **Orders registry** (hire, leave, business trip, transfer, salary change, dismissal) archived by month
- **Role-based access** — Admin / HR / Director
- **Audit log** (who changed what, when, from which IP) and soft delete with restore
- **Latin ↔ Cyrillic transliteration** for official documents
- **Automatic backups** and restore from the settings page
- **154 automated tests** (pytest)

| Employees | Staffing table |
|---|---|
| ![Employees](docs/screenshots/HR_2_employees.png) | ![Staffing table](docs/screenshots/HR_3_staff_schedule.png) |

## Tech stack

Python 3.12 · Django 5.1 · SQLite / PostgreSQL · docxtpl · python-docx · openpyxl ·
Bootstrap 5 · django-crispy-forms · Docker · pytest

## Project structure

```
config/          settings, urls
apps/core/       dashboard, audit log, document templates, company settings, backups
apps/accounts/   users and roles
apps/employees/  employee database, hiring wizard, Excel import/export
apps/orders/     orders, contracts, job descriptions, .docx generation
apps/structure/  departments, positions, staffing table
templates/       Bootstrap 5 pages
tests/           pytest test suite
```

## Getting started

```bash
python -m venv venv
venv\Scripts\activate            # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # set your own SECRET_KEY
python manage.py migrate
python manage.py seed_initial_data           # demo users, departments, positions
python manage.py seed_employees_and_orders   # optional demo employees
python manage.py runserver
```

Open http://127.0.0.1:8000 and sign in with a demo user (`admin`, `hr_manager` or `director`;
passwords are in `apps/core/management/commands/seed_initial_data.py` — change them for real use).

**Docker:** `docker-compose up --build` (PostgreSQL + web).

**Tests:** `pytest`

## Note

All names and data in the screenshots are fictional demo data.
