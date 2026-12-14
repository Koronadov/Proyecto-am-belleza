"""Validación de la configuración de Webpay al arrancar Django (hallazgo M3).

Regla: el ambiente de INTEGRACIÓN (credenciales públicas de prueba, sin cobro real)
solo se usa en desarrollo (DEBUG=True) o si se pide explícitamente con
WEBPAY_PERMITIR_INTEGRACION=True (por ejemplo, un servidor de demostración). Una
instalación de producción (DEBUG=False) sin WEBPAY_AMBIENTE=produccion no arranca:
así nunca acepta en silencio las tarjetas de prueba de Transbank como pagos reales.
"""

from django.core.exceptions import ImproperlyConfigured

AMBIENTES = ("integracion", "produccion")


def validar_webpay(*, debug, ambiente, codigo_comercio, api_key, permitir_integracion=False):
    """Lanza ImproperlyConfigured con un mensaje claro si la configuración es insegura."""
    if ambiente not in AMBIENTES:
        raise ImproperlyConfigured(
            f"WEBPAY_AMBIENTE={ambiente!r} no es válido. Usa 'integracion' o 'produccion'."
        )
    if ambiente == "produccion":
        if not (codigo_comercio and api_key):
            raise ImproperlyConfigured(
                "Webpay en producción requiere WEBPAY_CODIGO_COMERCIO y WEBPAY_API_KEY."
            )
        if not codigo_comercio.isdigit():
            raise ImproperlyConfigured("WEBPAY_CODIGO_COMERCIO debe tener solo dígitos.")
        return
    if not debug and not permitir_integracion:
        raise ImproperlyConfigured(
            "DEBUG=False con Webpay en ambiente de INTEGRACIÓN: se aceptarían tarjetas de "
            "prueba sin cobro real. En producción define WEBPAY_AMBIENTE=produccion con "
            "WEBPAY_CODIGO_COMERCIO y WEBPAY_API_KEY. Para una demostración sin dinero real, "
            "define explícitamente WEBPAY_PERMITIR_INTEGRACION=True."
        )
