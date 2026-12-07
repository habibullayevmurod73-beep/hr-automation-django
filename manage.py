#!/usr/bin/env python
"""Django'ning ma'muriy vazifalari uchun buyruqlar satri dasturi."""
import os
import sys

def main():
    """Ma'muriy vazifalarni bajarish."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django yuklanmadi. U o'rnatilganiga va virtual muhit (venv) "
            "faollashtirilganiga ishonch hosil qiling."
        ) from exc
    execute_from_command_line(sys.argv)

if __name__ == '__main__':
    main()
