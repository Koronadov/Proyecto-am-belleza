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
    "config.middleware.ContentSecurityPolicyMiddleware",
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
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])  # ej. https://ambelleza.cl

# HTTPS y cabeceras de seguridad. En desarrollo (DEBUG=True) quedan desactivadas.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=not DEBUG)
# HSTS empieza en 1 hora: súbelo (p. ej. 31536000) cuando HTTPS funcione bien en todo el sitio.
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0 if DEBUG else 3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Solo detrás de un proxy (nginx, balanceador) que termina TLS y SIEMPRE fija o borra
# X-Forwarded-Proto. Sin proxy, activarlo permitiría falsificar "https".
if env.bool("USAR_PROXY_HTTPS", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Cuántos proxies de confianza hay delante de Django (0 = ninguno). Con nginx delante,
# 1: los límites de intentos usan la IP real del cliente (X-Forwarded-For) en vez de
# la del proxy, que haría compartir un mismo contador a todas las clientas.
# Con 0 se ignora X-Forwarded-For (el cliente podría falsificarlo).
PROXIES_DE_CONFIANZA = env.int("PROXIES_DE_CONFIANZA", default=0)

# Sesiones: las clientas mantienen la de Django (2 semanas). Las cuentas del panel
# expiran antes porque dan acceso a datos personales y pedidos (pedidos/apps.py).
SESION_PERSONAL_SEGUNDOS = env.int("SESION_PERSONAL_SEGUNDOS", default=8 * 60 * 60)

# Content-Security-Policy (config/middleware.py): "enforce" (aplica), "report-only"
# (solo informa en la consola del navegador) u "off".
CSP_MODO = env("CSP_MODO", default="enforce")

# Caché: la usa el límite de intentos de inicio de sesión. Con varios procesos
# (gunicorn) debe ser compartida, p. ej. CACHE_URL=redis://127.0.0.1:6379/1
# o CACHE_URL=dbcache://cache_tabla (tras "python manage.py createcachetable").
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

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
# Con DEBUG=False la integración solo se permite con WEBPAY_PERMITIR_INTEGRACION=True
# explícito (config/validacion_webpay.py): un despliegue mal configurado no arranca.
WEBPAY_AMBIENTE = env("WEBPAY_AMBIENTE", default="integracion")
WEBPAY_CODIGO_COMERCIO = env("WEBPAY_CODIGO_COMERCIO", default="")
WEBPAY_API_KEY = env("WEBPAY_API_KEY", default="")
WEBPAY_PERMITIR_INTEGRACION = env.bool("WEBPAY_PERMITIR_INTEGRACION", default=False)

from config.validacion_webpay import validar_webpay  # noqa: E402

validar_webpay(
    debug=DEBUG,
    ambiente=WEBPAY_AMBIENTE,
    codigo_comercio=WEBPAY_CODIGO_COMERCIO,
    api_key=WEBPAY_API_KEY,
    permitir_integracion=WEBPAY_PERMITIR_INTEGRACION,
)

# Costo fijo del despacho a domicilio, en pesos (el retiro en tienda es gratis).
COSTO_DESPACHO = env.int("COSTO_DESPACHO", default=3990)
