"""Django sozlamalari: HR Yordamchisi - Kadrlar Bo'limi Avtomatlashtirish Tizimi."""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Asosiy katalog yo'li
BASE_DIR = Path(__file__).resolve().parent.parent

# 'apps' papkasini Python yo'liga qo'shish
sys.path.insert(0, os.path.join(BASE_DIR, 'apps'))

# .env faylini yuklash
load_dotenv(os.path.join(BASE_DIR, '.env'))

# Maxfiy kalit va debug rejimi
SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-hr-system-default-key')
DEBUG = os.getenv('DEBUG', 'True').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = [host.strip() for host in os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if host.strip()]

INSECURE_DEFAULT_SECRET_KEY = 'django-insecure-hr-system-default-key'
if not DEBUG and SECRET_KEY == INSECURE_DEFAULT_SECRET_KEY:
    raise RuntimeError(
        "DEBUG=False bo'lganda standart (insecure) SECRET_KEY bilan ishga tushirib bo'lmaydi. "
        ".env faylida noyob SECRET_KEY o'rnating."
    )

# Reverse-proxy (nginx va h.k.) orqasida ishlaganda True qilib, X-Forwarded-For headerini
# audit jurnalidagi haqiqiy klient IP manzili sifatida ishonib qabul qilish uchun yoqing.
TRUST_X_FORWARDED_FOR = os.getenv('TRUST_X_FORWARDED_FOR', 'False').lower() in ('true', '1', 'yes')

# O'rnatilgan ilovalar
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Uchinchi tomon kutubxonalari
    'crispy_forms',
    'crispy_bootstrap5',

    # Ichki ilovalar
    'apps.core',
    'apps.accounts',
    'apps.structure',
    'apps.employees',
    'apps.orders',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'apps.core.middleware.CurrentUserMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.core.middleware.AutoBackupMiddleware',
    'apps.core.middleware.ScriptMiddleware',   # eng oxirida — tayyor HTML ni lotin/kirillga o'giradi
]

# Kunlik avtomatik zaxira (testlarda o'chiriladi)
import sys as _sys
AUTO_BACKUP_ENABLED = 'pytest' not in _sys.modules and os.getenv('AUTO_BACKUP', 'True').lower() in ('true', '1', 'yes')
BACKUP_DIR = os.path.join(BASE_DIR, 'backups', 'auto')

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.company_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Ma'lumotlar bazasi konfiguratsiyasi
DB_ENGINE = os.getenv('DB_ENGINE', 'sqlite').lower()

if DB_ENGINE == 'postgresql':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME', 'hr_database'),
            'USER': os.getenv('DB_USER', 'postgres'),
            'PASSWORD': os.getenv('DB_PASSWORD', 'postgres'),
            'HOST': os.getenv('DB_HOST', 'localhost'),
            'PORT': os.getenv('DB_PORT', '5432'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Maxsus foydalanuvchi modeli
AUTH_USER_MODEL = 'accounts.User'

# Parol tekshiruvchilari
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Til va vaqt sozlamalari
LANGUAGE_CODE = 'uz'
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True

# Statik va Media fayllar
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
STATICFILES_DIRS = [os.path.join(BASE_DIR, 'static')]

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Crispy Forms
CRISPY_ALLOWED_TEMPLATE_PACKS = 'bootstrap5'
CRISPY_TEMPLATE_PACK = 'bootstrap5'

# Standart auto field
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Tashkilot standart ma'lumotlari
ORG_NAME = os.getenv('ORG_NAME', 'Kadrlar Bo\'limi')
ORG_LEADER_TITLE = os.getenv('ORG_LEADER_TITLE', 'Bosh direktor')

# Kirish / Chiqish URL lari
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# Production xavfsizlik sozlamalari (faqat DEBUG=False bo'lganda yoqiladi)
if not DEBUG:
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'True').lower() in ('true', '1', 'yes')
    CSRF_COOKIE_SECURE = os.getenv('CSRF_COOKIE_SECURE', 'True').lower() in ('true', '1', 'yes')
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
