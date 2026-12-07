"""Zaxiradan tiklash: python manage.py restore_data <zaxira.zip>  (dastur ochilmay qolganda ham ishlaydi)."""

from django.core.management.base import BaseCommand, CommandError

from apps.core.backup import BackupError, restore_backup


class Command(BaseCommand):
    help = "Zaxira .zip faylidan bazani va fayllarni tiklash. Joriy holat avval 'pre-restore' zaxiraga saqlanadi."

    def add_arguments(self, parser):
        parser.add_argument('zip_path')
        parser.add_argument('--yes', action='store_true', help="Tasdiqlashsiz bajarish")

    def handle(self, *args, **options):
        if not options['yes']:
            answer = input("Joriy ma'lumotlar zaxiradagi bilan to'liq almashtiriladi. Davom etamizmi? (ha/yo'q): ")
            if answer.strip().lower() not in ('ha', 'yes', 'y'):
                self.stdout.write("Bekor qilindi.")
                return
        try:
            result = restore_backup(options['zip_path'])
        except BackupError as e:
            raise CommandError(str(e))
        self.stdout.write(self.style.SUCCESS(
            f"Tiklandi. Fayllar: {result['files']}, avvalgi holat saqlandi: {result['safety_backup']}"))
