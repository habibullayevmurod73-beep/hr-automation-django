"""Zaxira nusxa olish: python manage.py backup_data [--kind manual|auto]  (Windows Task Scheduler uchun ham mos)."""

from django.core.management.base import BaseCommand

from apps.core.backup import create_backup


class Command(BaseCommand):
    help = "Bazaning va fayllarning zaxira nusxasini olish (backups/auto papkasiga)."

    def add_arguments(self, parser):
        parser.add_argument('--kind', choices=['manual', 'auto'], default='manual')

    def handle(self, *args, **options):
        path = create_backup(options['kind'])
        self.stdout.write(self.style.SUCCESS(f"Zaxira tayyor: {path}"))
