"""Configuracion de Django para el proyecto AM Belleza."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "config.apps.TiendaAdminConfig",   # django.contrib.admin con acceso restringido
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "clientes",
    "catalogo",
    "pedidos",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "pedidos.context_processors.carrito",
                "catalogo.context_processors.contacto",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
    }
}

# Modelo de usuario propio: el login es por email y agrega telefono.
AUTH_USER_MODEL = "clientes.Usuario"

# Las rutas privadas mandan a la portada con la ventana "Acceder" abierta.
LOGIN_URL = "/?acceder=1"
LOGOUT_REDIRECT_URL = "/"

# Sesiones: cookie HttpOnly (por defecto), SameSite=Lax y solo HTTPS en producción.
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"   # destino de collectstatic (produccion)
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"          # imagenes de productos subidas por la admin

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Webpay Plus (Transbank). Sin variables en el .env se usa el ambiente de INTEGRACIÓN
# con las credenciales públicas de prueba de Transbank (no se cobra dinero real).
# En producción: WEBPAY_AMBIENTE=produccion + código de comercio y API key propios.
WEBPAY_AMBIENTE = env("WEBPAY_AMBIENTE", default="integracion")
WEBPAY_CODIGO_COMERCIO = env("WEBPAY_CODIGO_COMERCIO", default="")
WEBPAY_API_KEY = env("WEBPAY_API_KEY", default="")
if WEBPAY_AMBIENTE == "produccion" and not (WEBPAY_CODIGO_COMERCIO and WEBPAY_API_KEY):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("Webpay en producción requiere WEBPAY_CODIGO_COMERCIO y WEBPAY_API_KEY.")

# Costo fijo del despacho a domicilio, en pesos (el retiro en tienda es gratis).
COSTO_DESPACHO = env.int("COSTO_DESPACHO", default=3990)
