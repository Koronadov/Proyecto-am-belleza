"""Límites de intentos compartidos por la tienda y el panel.

Los dos formularios de inicio de sesión (la ventana «Acceder» de la tienda y
/admin/login/) usan los MISMOS contadores: bloquear un correo en uno lo bloquea
también en el otro. Antes el panel no tenía límite y permitía saltarse el de la
tienda (auditoría 2026-12-14, N1).

Los contadores viven en la caché (settings.CACHES). Con varios procesos debe ser
compartida (Redis o dbcache), si no cada proceso cuenta por su lado.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache

# Inicio de sesión: ventana de 15 minutos. Tres contadores: misma IP + mismo correo;
# un correo desde cualquier IP (ataque distribuido); una IP contra muchos correos
# (password spraying).
MAX_INTENTOS = 5
MAX_INTENTOS_CORREO = 10
MAX_INTENTOS_IP = 30
BLOQUEO_SEGUNDOS = 15 * 60

MENSAJE_BLOQUEO = "Demasiados intentos fallidos. Espera 15 minutos e inténtalo de nuevo."


def ip_cliente(request):
    """IP de quien hace la petición.

    Sin proxy es REMOTE_ADDR. Detrás de N proxies de confianza (PROXIES_DE_CONFIANZA=N,
    p. ej. 1 con nginx), REMOTE_ADDR es la IP del proxy y la del cliente es la que
    agregó el primero de ellos en X-Forwarded-For: la N-ésima contando desde la
    derecha. Las de más a la izquierda las escribe el cliente y no son de fiar.
    """
    proxies = getattr(settings, "PROXIES_DE_CONFIANZA", 0)
    remota = request.META.get("REMOTE_ADDR", "")
    if proxies <= 0:
        return remota
    cadena = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if ip.strip()]
    return cadena[-proxies] if len(cadena) >= proxies else remota


def _hash(texto):
    # El correo va resumido en la clave: largo acotado y sin caracteres raros para la caché.
    return hashlib.sha256(texto.strip().lower().encode()).hexdigest()[:32]


def claves_login(request, email):
    ip, correo = ip_cliente(request), _hash(email)
    return [
        (f"login-fallidos:{ip}:{correo}", MAX_INTENTOS),
        (f"login-fallidos-correo:{correo}", MAX_INTENTOS_CORREO),
        (f"login-fallidos-ip:{ip}", MAX_INTENTOS_IP),
    ]


def sumar(clave, segundos):
    """Incremento atómico en cachés compartidas (Redis, Memcached, BD)."""
    cache.add(clave, 0, segundos)
    try:
        cache.incr(clave)
    except ValueError:  # expiró entre add() e incr()
        cache.set(clave, 1, segundos)


def superado(clave, maximo):
    return cache.get(clave, 0) >= maximo


def login_bloqueado(claves):
    return any(superado(clave, maximo) for clave, maximo in claves)


def registrar_fallo(claves):
    for clave, _ in claves:
        sumar(clave, BLOQUEO_SEGUNDOS)


def registrar_exito(claves):
    # Se reinician los contadores del correo; el de la IP sigue (frena el spraying).
    cache.delete_many([clave for clave, _ in claves[:2]])
