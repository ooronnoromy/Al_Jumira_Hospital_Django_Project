import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
# The hospital LAN server (docs/LAN_SERVER.md) keeps its own settings file, so it never picks up
# development values from .env. A wrong path must stop the start, not fall back to defaults.
ENV_FILE = Path(os.getenv('HMS_ENV_FILE') or BASE_DIR / '.env')
if os.getenv('HMS_ENV_FILE') and not ENV_FILE.is_file():
    raise ImproperlyConfigured(f'HMS_ENV_FILE does not exist: {ENV_FILE}')
load_dotenv(ENV_FILE)

PRODUCTION = os.getenv('DJANGO_ENV') == 'production' or bool(os.getenv('RAILWAY_ENVIRONMENT_ID'))
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'development-only-change-this')
# Public address of the attendance device service (manage.py device_server), for example wss://devices.up.railway.app
DEVICE_SERVER_URL = os.getenv('DEVICE_SERVER_URL', '').strip().rstrip('/')
if DEVICE_SERVER_URL and '://' not in DEVICE_SERVER_URL:
    DEVICE_SERVER_URL = 'wss://' + DEVICE_SERVER_URL
DEBUG = os.getenv('DJANGO_DEBUG', '0' if PRODUCTION else '1') == '1'
if PRODUCTION and (DEBUG or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5):
    raise ImproperlyConfigured('Production requires DJANGO_DEBUG=0 and a strong DJANGO_SECRET_KEY of at least 50 characters.')
ALLOWED_HOSTS = [x.strip() for x in os.getenv('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost').split(',') if x.strip()]
railway_domain = os.getenv('RAILWAY_PUBLIC_DOMAIN', '').strip()
if railway_domain:
    ALLOWED_HOSTS.append(railway_domain)
if PRODUCTION:
    ALLOWED_HOSTS.append('healthcheck.railway.app')
CSRF_TRUSTED_ORIGINS = [x.strip() for x in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if x.strip()]
if railway_domain:
    CSRF_TRUSTED_ORIGINS.append('https://' + railway_domain)

INSTALLED_APPS = [

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'pulse_hms.staticfiles.HospitalStaticFilesConfig',

    'hospital',
    'care',

]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'pulse_hms.security.SecurityHeadersMiddleware',
    'pulse_hms.static_cache.DevelopmentStaticCacheMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.gzip.GZipMiddleware',

    'django.contrib.sessions.middleware.SessionMiddleware',

    'django.middleware.common.CommonMiddleware',

    'django.middleware.csrf.CsrfViewMiddleware',

    'django.contrib.auth.middleware.AuthenticationMiddleware',

    'django.contrib.messages.middleware.MessageMiddleware',
    'pulse_hms.session_idle.SessionIdleMiddleware',
    'care.identity.SharedStaffMiddleware',

    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
# Behind Railway's proxy every request arrives from the proxy's address; read the
# visitor's address from the proxy so per-IP login limits apply per visitor.
if os.getenv('TRUST_PROXY_FORWARDED_FOR', '1' if os.getenv('RAILWAY_ENVIRONMENT_ID') else '0') == '1':
    MIDDLEWARE.insert(0, 'pulse_hms.security.ForwardedClientIPMiddleware')
ROOT_URLCONF = 'pulse_hms.urls'
WSGI_APPLICATION = 'pulse_hms.wsgi.application'
ASGI_APPLICATION = 'pulse_hms.asgi.application'

TEMPLATES = [
    {
        'NAME': 'care_jinja',
        'BACKEND': 'django.template.backends.jinja2.Jinja2',
        'DIRS': [BASE_DIR / 'care' / 'templates'],
        'APP_DIRS': False,
        'OPTIONS': {'environment': 'care.jinja2.environment'},
    },
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates"
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },

    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "DIRS": [
            BASE_DIR / "templates"
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "environment": "hospital.jinja2.environment",
        },
    },
]

database_url = os.getenv('DATABASE_URL', '').strip()
if database_url:
    DATABASES = {'default': dj_database_url.parse(database_url, conn_max_age=60, conn_health_checks=True)}
    if PRODUCTION and DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
        raise ImproperlyConfigured('DATABASE_URL must point to PostgreSQL in production.')
    DATABASES['default']['ATOMIC_REQUESTS'] = True
elif os.getenv('USE_SQLITE', '0') == '1':
    if PRODUCTION:
        raise ImproperlyConfigured('Use PostgreSQL in production; set DATABASE_URL.')
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / os.getenv('SQLITE_NAME', 'dev.sqlite3'),
            'ATOMIC_REQUESTS': True,
        }
    }
else:
    if PRODUCTION and not all(os.getenv(key) for key in ('POSTGRES_DB', 'POSTGRES_USER', 'POSTGRES_PASSWORD', 'POSTGRES_HOST')):
        raise ImproperlyConfigured('Set DATABASE_URL or all POSTGRES connection variables in production.')
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('POSTGRES_DB', 'hospital_db'),
            'USER': os.getenv('POSTGRES_USER', 'hospital_user'),
            'PASSWORD': os.getenv('POSTGRES_PASSWORD', 'change-me'),
            'HOST': os.getenv('POSTGRES_HOST', '127.0.0.1'),
            'PORT': os.getenv('POSTGRES_PORT', '5432'),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
            'ATOMIC_REQUESTS': True,
        }
    }

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Dhaka'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = Path(os.getenv('HMS_STATIC_ROOT') or BASE_DIR / 'staticfiles')
STATICFILES_DIRS = [BASE_DIR / 'static']
WHITENOISE_USE_FINDERS = DEBUG
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': ('whitenoise.storage.CompressedStaticFilesStorage' if DEBUG
                                 else 'whitenoise.storage.CompressedManifestStaticFilesStorage')},
}
ADVERTISEMENT_ROOT = Path(os.getenv('ADVERTISEMENT_ROOT', str(BASE_DIR / 'assets' / 'advertisements')))

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'SAMEORIGIN'
if PRODUCTION:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    X_FRAME_OPTIONS = 'DENY'
CSRF_FAILURE_VIEW = 'care.csrf.csrf_failure'

# Form/JSON body limit. File contents are not counted here (advertisement videos up to
# 150 MB are checked in their own view), so this only caps ordinary posts.
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
APPEND_SLASH = False
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'
CARE_PUBLIC_BASE_URL = os.getenv('PUBLIC_BASE_URL', '').rstrip('/')
# Email alerts (hospital/email_notifications.py). Nothing is sent until user and password are set.
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com').strip()
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '').strip() or 587)
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '').strip()
if EMAIL_HOST == 'smtp.gmail.com':
    EMAIL_HOST_PASSWORD = EMAIL_HOST_PASSWORD.replace(' ', '')  # Google shows App passwords in groups of four
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_USE_TLS = not EMAIL_USE_SSL
EMAIL_TIMEOUT = 20
DEFAULT_FROM_EMAIL = os.getenv('EMAIL_FROM', '').strip() or f'Al-Jumira Hospital <{EMAIL_HOST_USER}>'
TURNSTILE_SITE_KEY = os.getenv('TURNSTILE_SITE_KEY', '').strip()
TURNSTILE_SECRET_KEY = os.getenv('TURNSTILE_SECRET_KEY', '').strip()
# Hostnames of an in-hospital server whose staff sign in without internet (no Turnstile).
# Only private-network visitors using one of these names are exempt; always empty on Railway.
LAN_SIGN_IN_HOSTS = [] if os.getenv('RAILWAY_ENVIRONMENT_ID') else [
    x.strip().lower() for x in os.getenv('LAN_SIGN_IN_HOSTS', '').split(',') if x.strip()]
SESSION_COOKIE_NAME = 'al_jumira_session'
SESSION_COOKIE_AGE = 8 * 3600
SESSION_SAVE_EVERY_REQUEST = True
# Signed-in sessions end after this long without activity (0 disables). See pulse_hms/session_idle.py.
SESSION_IDLE_SECONDS = max(0, int(os.getenv('SESSION_IDLE_MINUTES', '30') or 0)) * 60

# Django's default production handler emails admins; Railway needs tracebacks on
# stderr so a failed request can be diagnosed without enabling DEBUG publicly.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {
        'django': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
    },
}
