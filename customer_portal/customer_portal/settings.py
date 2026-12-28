
import os
import secrets
import sys
import urllib.parse
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.append(str(BASE_DIR.parent))

load_dotenv(os.path.join(BASE_DIR, '.env'))
load_dotenv(os.path.join(BASE_DIR.parent, '.env'))

# Django's MySQL backend looks for mysqlclient (MySQLdb). On Windows that
# native package often cannot be installed, so PyMySQL stands in for it.
try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:
    pass


def _django_secret_key() -> str:
    """Use DJANGO_SECRET_KEY when it is set. Otherwise keep a random key in
    customer_portal/.django_secret so restarts do not log everyone out and
    the process never falls back to a publicly known default.
    """
    configured = (os.getenv("DJANGO_SECRET_KEY") or "").strip()
    if configured and not configured.startswith("django-insecure-"):
        return configured

    key_path = BASE_DIR / ".django_secret"
    try:
        existing = key_path.read_text(encoding="utf-8").strip() if key_path.exists() else ""
        if len(existing) >= 32:
            return existing
        generated = secrets.token_urlsafe(48)
        key_path.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return secrets.token_urlsafe(48)


SECRET_KEY = _django_secret_key()

# Debug stays off unless a developer opts in. The old default of True
# exposed tracebacks on any host.
DEBUG = os.getenv('DJANGO_DEBUG', 'False') == 'True'

# Extra hosts (LAN IP, public IP, tunnel, Tailscale) come from the environment
# only — never from source defaults.
PORTAL_REMOTE_HOST = (os.getenv("PORTAL_REMOTE_HOST") or "").strip()
PORTAL_PUBLIC_HOST = (os.getenv("PORTAL_PUBLIC_HOST") or "").strip()
PORTAL_BIND_PORT = (os.getenv("PORTAL_BIND_PORT") or "8000").strip()
PORTAL_CLOUDFLARE_HOST = (os.getenv("PORTAL_CLOUDFLARE_HOST") or "").strip()
PORTAL_TAILSCALE_HOST = (os.getenv("PORTAL_TAILSCALE_HOST") or "").strip()


def _portal_extra_hosts():
    return [
        host for host in (
            PORTAL_REMOTE_HOST,
            PORTAL_PUBLIC_HOST,
            PORTAL_CLOUDFLARE_HOST,
            PORTAL_TAILSCALE_HOST,
        )
        if host
    ]


def _origins_for(host):
    if not host:
        return []
    origins = [f"http://{host}", f"https://{host}"]
    if PORTAL_BIND_PORT:
        origins.extend([
            f"http://{host}:{PORTAL_BIND_PORT}",
            f"https://{host}:{PORTAL_BIND_PORT}",
        ])
    return origins


_allowed = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0")
ALLOWED_HOSTS = [host.strip() for host in _allowed.split(",") if host.strip()]
for _host in _portal_extra_hosts():
    if _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)

_csrf_raw = os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "")
if _csrf_raw.strip():
    CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in _csrf_raw.split(",") if origin.strip()]
else:
    CSRF_TRUSTED_ORIGINS = [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    for _host in _portal_extra_hosts():
        for _origin in _origins_for(_host):
            if _origin not in CSRF_TRUSTED_ORIGINS:
                CSRF_TRUSTED_ORIGINS.append(_origin)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'portal',
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
        'portal.api_auth.CustomerSessionAuthentication',
    ],
    # Deliberately empty: every view sets its own permission_classes explicitly,
    # mirroring how the remaining server-rendered Django views (get_customer_data,
    # credit_customers_view, the CSV exports) already wrap themselves in
    # @staff_required(...) today.
    'DEFAULT_PERMISSION_CLASSES': [],
}

# Bumped on each frontend build; used as a cache-busting query param on the
# SPA's built assets (see templates/spa/shell.html).
SPA_BUILD_VERSION = '171'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'customer_portal.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'portal.context_processors.feature_flags',
            ],
        },
    },
]

WSGI_APPLICATION = 'customer_portal.wsgi.application'


def get_database_url():
    """Get database URL from environment, supporting both MySQL and SQLite like the main app.
    Defaults to SQLite at project root (fbr_invoices.db) which matches desktop app.
    """
    server = os.getenv("DB_SERVER")
    if server:
        user = os.getenv("DB_USER", "root")
        password = os.getenv("DB_PASSWORD", "")
        port = os.getenv("DB_PORT", "3306")
        name = os.getenv("DB_NAME", "fbr_invoice_uploader")
        encoded_password = urllib.parse.quote_plus(password)
        return f"mysql+pymysql://{user}:{encoded_password}@{server}:{port}/{name}"
    
    # Use the SQLite database at project root (matches desktop app's database)
    parent_db = BASE_DIR.parent / "fbr_invoices.db"
    if parent_db.exists():
        print(f"Using SQLite database at: {parent_db}")
        return f"sqlite:///{parent_db}"
    
    return f"sqlite:///{BASE_DIR.parent / 'fbr_invoice_uploader.db'}"


DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

db_url = get_database_url()
if 'mysql' in db_url:
    DATABASES['default'] = {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv("DB_NAME", "fbr_invoice_uploader"),
        'USER': os.getenv("DB_USER", "root"),
        'PASSWORD': os.getenv("DB_PASSWORD", ""),
        'HOST': os.getenv("DB_SERVER", "localhost"),
        'PORT': os.getenv("DB_PORT", "3306"),
        'OPTIONS': {
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
            'charset': 'utf8mb4',
        },
    }
else:
    sqlite_path = db_url.replace('sqlite:///', '')
    DATABASES['default'] = {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': sqlite_path,
        'OPTIONS': {
            'timeout': 20,
            'check_same_thread': False,
        },
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Karachi'
USE_I18N = True
USE_TZ = True

# Leading slash keeps asset URLs rooted at the host (/static/...) even on
# nested SPA routes like /custom-admin/invoices/create.
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Waitress does not serve /static/ by itself. WhiteNoise does.
# USE_FINDERS keeps live CSS/JS patches working without a collectstatic
# after every small change (same single live site, no second environment).
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True
WHITENOISE_MAX_AGE = 60


DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/custom-admin/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/custom-admin/login/'

# Only disable migration checks for unmanaged models, but keep migrations enabled for managed ones
# MIGRATION_MODULES = {
#     'portal': None,
# }
