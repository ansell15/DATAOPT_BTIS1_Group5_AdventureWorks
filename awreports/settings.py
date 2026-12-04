from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

# Read .env (KEY=value lines) so passwords stay out of the code and out of GitHub.
_env = BASE_DIR / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
# Off unless .env says DJANGO_DEBUG=1: with it off, errors show the app's own pages instead of Django's
# technical page with settings and code.
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
# The published site's domain(s) come from DJANGO_ALLOWED_HOSTS, e.g. "awreports-group5.azurewebsites.net".
_public_hosts = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]
ALLOWED_HOSTS = ["127.0.0.1", "localhost", *_public_hosts]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in _public_hosts]
if _public_hosts:
    # The host ends HTTPS in front of the app and says so in this header; cookies then only travel over HTTPS.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "reports.audit.AuditMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "awreports.urls"
WSGI_APPLICATION = "awreports.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "reports.context_processors.nav",
    ]},
}]

DATABASES = {
    # Our own data: users, roles, saved filters, notes, KPI targets.
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        # On the host, DJANGO_DB_PATH points outside the code folder so a redeploy doesn't wipe it.
        "NAME": os.environ.get("DJANGO_DB_PATH") or BASE_DIR / "db.sqlite3",
    },
    # AdventureWorks, read only through the aw_app login.
    "adventureworks": {
        "ENGINE": "mssql",
        "NAME": os.environ.get("AW_NAME", "AdventureWorks2019"),
        "USER": os.environ.get("AW_USER", "aw_app"),
        "PASSWORD": os.environ.get("AW_PASSWORD", ""),
        "HOST": os.environ.get("AW_HOST", r"localhost\MSSQLSERVER2019"),
        "PORT": "",
        "OPTIONS": {
            "driver": "ODBC Driver 18 for SQL Server",
            "extra_params": "Encrypt=yes;TrustServerCertificate=yes",
        },
    },
}
DATABASE_ROUTERS = ["awreports.routers.AdventureWorksRouter"]

AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"

# With debug off, Django would only email a crash to admins. Print it in the runserver terminal instead, as the
# 500 page tells the user, along with the app's own errors (such as a failed AdventureWorks query).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "reports": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}
