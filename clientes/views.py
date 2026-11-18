"""Inicio de sesión, registro y cierre de sesión de la tienda.

Las ventanas de la portada envían JSON por fetch (con token CSRF). Las sesiones
las maneja Django: login() rota el identificador de sesión para evitar fijación
de sesión, y la cookie es HttpOnly.
"""

import json

from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

Usuario = get_user_model()

MAX_INTENTOS = 5
BLOQUEO_SEGUNDOS = 15 * 60


def _datos(request):
    try:
        datos = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _texto(datos, campo):
    valor = datos.get(campo, "")
    return valor.strip() if isinstance(valor, str) else ""


def _destino(request, siguiente):
    """Solo redirige a rutas de este mismo sitio (evita redirecciones abiertas)."""
    if siguiente and url_has_allowed_host_and_scheme(
        siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return siguiente
    return reverse("catalogo:inicio")


def _clave_intentos(request, email):
    ip = request.META.get("REMOTE_ADDR", "")
    return f"login-fallidos:{ip}:{email.lower()}"


@require_POST
def acceder(request):
    datos = _datos(request)
    email = _texto(datos, "email")
    password = datos.get("password") if isinstance(datos.get("password"), str) else ""
    if not email or not password:
        return JsonResponse({"error": "Ingresa tu correo y contraseña."}, status=400)

    clave = _clave_intentos(request, email)
    if cache.get(clave, 0) >= MAX_INTENTOS:
        return JsonResponse(
            {"error": "Demasiados intentos fallidos. Espera 15 minutos e inténtalo de nuevo."},
            status=429,
        )

    usuario = authenticate(request, email=email, password=password)
    if usuario is None:
        cache.set(clave, cache.get(clave, 0) + 1, BLOQUEO_SEGUNDOS)
        # Mensaje genérico: no revela si el correo existe.
        return JsonResponse({"error": "Correo o contraseña incorrectos."}, status=401)

    cache.delete(clave)
    login(request, usuario)
    return JsonResponse(
        {
            "nombre": usuario.get_short_name(),
            "es_admin": usuario.is_staff,
            "redirigir": _destino(request, _texto(datos, "next")),
        }
    )


@require_POST
def registro(request):
    datos = _datos(request)
    nombre = _texto(datos, "nombre")
    email = _texto(datos, "email").lower()
    password = datos.get("password") if isinstance(datos.get("password"), str) else ""

    errores = []
    if not nombre or len(nombre) > 150:
        errores.append("Ingresa tu nombre (máximo 150 caracteres).")
    try:
        validate_email(email)
    except ValidationError:
        errores.append("Ingresa un correo válido.")
    if not errores and Usuario.objects.filter(email__iexact=email).exists():
        errores.append("Ya existe una cuenta con ese correo. Usa «Acceder».")
    if not errores:
        try:
            validate_password(password, Usuario(email=email, nombre=nombre))
        except ValidationError as e:
            errores.extend(e.messages)
    if errores:
        return JsonResponse({"error": " ".join(errores)}, status=400)

    # Siempre cliente normal: los permisos de administración solo se dan desde /admin/.
    usuario = Usuario.objects.create_user(email=email, password=password, nombre=nombre)
    login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
    return JsonResponse({"nombre": usuario.get_short_name(), "redirigir": reverse("catalogo:inicio")})
