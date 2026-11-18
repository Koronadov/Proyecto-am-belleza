"""Pago con Webpay Plus (Transbank).

Por defecto usa el ambiente de INTEGRACIÓN con las credenciales públicas de prueba
que Transbank entrega para desarrollo (código de comercio 597055555532). En ese
ambiente no se mueve dinero real. Tarjetas de prueba:

    VISA       4051 8856 0044 6623   CVV 123   cualquier fecha futura
    Mastercard 5186 0595 5959 0568   CVV 123   (resultado: RECHAZADA)
    RUT 11.111.111-1   clave 123   (en la pantalla del "banco" simulado)

Para producción se definen WEBPAY_AMBIENTE=produccion, WEBPAY_CODIGO_COMERCIO y
WEBPAY_API_KEY en el .env (credenciales que entrega Transbank al comercio).

Flujo:
1. crear_transaccion() → Transbank devuelve token + url; el navegador se envía a
   esa url con token_ws (formulario POST auto-enviado).
2. El cliente paga y Transbank lo devuelve a WEBPAY_RETURN_URL con token_ws
   (pago terminado), TBK_TOKEN (anuló en el formulario) o solo
   TBK_ORDEN_COMPRA (se le acabó el tiempo).
3. Con token_ws se llama confirmar() (commit): solo ahí el pago queda aprobado.
"""

from django.conf import settings
from transbank.common.integration_api_keys import IntegrationApiKeys
from transbank.common.integration_commerce_codes import IntegrationCommerceCodes
from transbank.error.transbank_error import TransbankError
from transbank.webpay.webpay_plus.transaction import Transaction

__all__ = ["TransbankError", "crear_transaccion", "confirmar", "aprobado", "orden_de_compra"]

PREFIJO_ORDEN = "AM"


def _transaccion():
    ambiente = getattr(settings, "WEBPAY_AMBIENTE", "integracion")
    if ambiente == "produccion":
        return Transaction.build_for_production(
            settings.WEBPAY_CODIGO_COMERCIO, settings.WEBPAY_API_KEY
        )
    return Transaction.build_for_integration(
        IntegrationCommerceCodes.WEBPAY_PLUS, IntegrationApiKeys.WEBPAY
    )


def orden_de_compra(pedido):
    """buy_order de Transbank (máx. 26 caracteres): AM + número de pedido."""
    return f"{PREFIJO_ORDEN}{pedido.pk}"


def pedido_id_desde_orden(orden):
    if orden and orden.startswith(PREFIJO_ORDEN) and orden[len(PREFIJO_ORDEN):].isdigit():
        return int(orden[len(PREFIJO_ORDEN):])
    return None


def crear_transaccion(pedido, session_id, return_url):
    """Devuelve {"token": ..., "url": ...}. Lanza TransbankError si falla."""
    return _transaccion().create(
        orden_de_compra(pedido), session_id[:61] or "invitado", int(pedido.total), return_url
    )


def confirmar(token):
    """Commit de la transacción. Lanza TransbankError si el token no es válido."""
    return _transaccion().commit(token)


def aprobado(respuesta, pedido):
    """El pago vale solo si Transbank lo autorizó y coincide orden y monto."""
    return (
        respuesta.get("response_code") == 0
        and respuesta.get("status") == "AUTHORIZED"
        and respuesta.get("buy_order") == orden_de_compra(pedido)
        and int(respuesta.get("amount") or 0) == int(pedido.total)
    )
