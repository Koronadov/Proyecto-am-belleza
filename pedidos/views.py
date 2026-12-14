import json
import logging
import secrets
from datetime import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Prefetch
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from catalogo.models import HistorialInventario, Producto
from catalogo.views import pesos
from clientes import limites

from . import carrito as servicio
from . import stock, webpay
from .forms import CheckoutForm
from .models import DetallePedido, MovimientoFinanciero, Pedido

log = logging.getLogger(__name__)

# Pedidos iniciados en esta sesión: permiten ver el comprobante (también a invitados)
# y, una vez aprobados, descontar del carrito lo comprado.
SESION_PEDIDOS = "pedidos_webpay"
SESION_DESCONTADOS = "pedidos_descontados"

# Cada checkout reserva stock durante 30 minutos sin pagar. Sin límite, cualquiera
# (incluso sin cuenta) podría dejar la tienda «sin stock» con pedidos que nunca paga
# (auditoría 2026-12-14, N3).
MAX_CHECKOUTS_IP = 5
VENTANA_CHECKOUT_SEGUNDOS = Pedido.MINUTOS_ANTES_DE_ELIMINAR * 60

TIPOS_PAGO = {
    "VD": "Débito",
    "VP": "Prepago",
    "VN": "Crédito",
    "VC": "Crédito en cuotas",
    "SI": "Crédito 3 cuotas sin interés",
    "S2": "Crédito 2 cuotas sin interés",
    "NC": "Crédito cuotas sin interés",
}


def _error(mensaje, status=400, **extra):
    return JsonResponse({"error": mensaje, **extra}, status=status)


def _leer_json(request):
    try:
        datos = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return datos if isinstance(datos, dict) else None


def _entero(valor):
    # bool es subclase de int: se rechaza explícitamente.
    if isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@require_GET
def ver_carrito(request):
    return JsonResponse(servicio.resumen(servicio.obtener_carrito(request)))


@require_POST
def modificar_carrito(request, accion):
    """POST /carrito/agregar/   {"producto_id": 5, "cantidad": 1}  → suma unidades
    POST /carrito/actualizar/ {"producto_id": 5, "cantidad": 3}  → fija la cantidad (0 = quitar)
    """
    datos = _leer_json(request)
    if datos is None:
        return _error("Solicitud inválida.")
    producto_id = _entero(datos.get("producto_id"))
    cantidad = _entero(datos.get("cantidad", 1))
    if producto_id is None or cantidad is None or cantidad < 0:
        return _error("Producto o cantidad inválidos.")

    producto = Producto.objects.filter(pk=producto_id, activo=True).first()
    if producto is None:
        return _error("El producto no existe o ya no está disponible.", status=404)

    carrito = servicio.obtener_carrito(request, crear=True)
    if accion == "agregar":
        if cantidad < 1:
            return _error("La cantidad debe ser al menos 1.")
        actual = carrito.detalles.filter(producto=producto).values_list("cantidad", flat=True).first() or 0
        cantidad += actual

    maximo = servicio.tope(producto)
    if cantidad > maximo and stock.liberar_vencidas():
        # Había reservas de pagos abandonados: el stock real puede ser mayor.
        producto.refresh_from_db()
        maximo = servicio.tope(producto)
    if cantidad > maximo:
        mensaje = (
            f"Solo quedan {maximo} unidades de {producto.nombre}."
            if maximo
            else f"{producto.nombre} está sin stock."
        )
        return _error(mensaje, status=409, carrito=servicio.resumen(carrito))

    servicio.fijar_cantidad(carrito, producto, cantidad)
    return JsonResponse(servicio.resumen(carrito))


@never_cache
@login_required
def mis_pedidos(request):
    """Ruta privada: cada cliente ve solo sus propios pedidos."""
    pedidos = (
        Pedido.objects.filter(usuario=request.user)
        .prefetch_related(
            Prefetch("detalles", queryset=DetallePedido.objects.select_related("producto"))
        )
        .order_by("-fecha_pedido")
    )
    return render(request, "pedidos/mis_pedidos.html", {"pedidos": pedidos})


# ---------------------------------------------------------------------------
# Checkout y pago con Webpay Plus
# ---------------------------------------------------------------------------
def _recordar(request, clave, pedido_id):
    lista = request.session.get(clave, [])
    if pedido_id not in lista:
        request.session[clave] = (lista + [pedido_id])[-20:]


def _costo_envio(metodo):
    return settings.COSTO_DESPACHO if metodo == Pedido.MetodoEnvio.DESPACHO else 0


def _crear_pedido(request, carrito, datos):
    """Congela el carrito en un Pedido pendiente de pago y RESERVA su stock (se
    descuenta ya; vuelve si el pago no se concreta). Devuelve (pedido, error)."""
    detalles = list(carrito.detalles.select_related("producto").order_by("id"))
    try:
        with transaction.atomic():
            stock.descontar(stock.lineas_de(detalles))
            return _guardar_pedido(request, detalles, datos), None
    except stock.StockInsuficiente as e:
        return None, f"Ya no queda stock suficiente de {e.nombre}. Revisa tu carrito."


def _guardar_pedido(request, detalles, datos):
    subtotal = sum(pesos(d.producto.precio_venta) * d.cantidad for d in detalles)
    envio = _costo_envio(datos["metodo_envio"])
    pedido = Pedido.objects.create(
        usuario=request.user if request.user.is_authenticated else None,
        nombre_comprador=datos["nombre"],
        email_comprador=datos["email"],
        telefono_comprador=datos["telefono"],
        direccion_envio=datos["direccion"],
        metodo_envio=datos["metodo_envio"],
        metodo_pago="Webpay Plus",
        subtotal=subtotal,
        costo_envio=envio,
        total=subtotal + envio,
        sesion_pago=secrets.token_urlsafe(32),
        stock_descontado=True,
    )
    DetallePedido.objects.bulk_create(
        DetallePedido(
            pedido=pedido,
            producto=d.producto,
            cantidad=d.cantidad,
            precio_unitario=pesos(d.producto.precio_venta),
            costo_unitario=d.producto.precio_costo,
        )
        for d in detalles
    )
    return pedido


@never_cache
@require_http_methods(["GET", "POST"])
def checkout(request):
    """Datos de la compradora + resumen; al confirmar se crea el pedido y se
    redirige a Webpay."""
    carrito = servicio.obtener_carrito(request)
    resumen = servicio.resumen(carrito)
    if not resumen["items"]:
        return redirect(reverse("catalogo:inicio") + "?carrito=1")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        clave_checkout = f"checkouts:{limites.ip_cliente(request)}"
        if form.is_valid() and limites.superado(clave_checkout, MAX_CHECKOUTS_IP):
            form.add_error(None, "Iniciaste demasiados pagos seguidos. Espera unos minutos "
                                 "y vuelve a intentarlo.")
        elif form.is_valid():
            stock.liberar_vencidas()  # devuelve reservas de pagos abandonados
            pedido, error = _crear_pedido(request, carrito, form.cleaned_data)
            if not error:
                limites.sumar(clave_checkout, VENTANA_CHECKOUT_SEGUNDOS)
            if error:
                form.add_error(None, error)
            else:
                try:
                    respuesta = webpay.crear_transaccion(
                        pedido,
                        request.build_absolute_uri(reverse("pedidos:webpay_retorno")),
                    )
                except webpay.TransbankError as e:
                    log.error("Webpay create falló para pedido %s: %s", pedido.pk, e)
                    _cancelar(pedido, Pedido.EstadoPago.RECHAZADO)
                    form.add_error(None, "No pudimos conectar con Webpay. Intenta nuevamente en unos minutos.")
                else:
                    pedido.transaccion_id = respuesta["token"]
                    pedido.save(update_fields=["transaccion_id"])
                    _recordar(request, SESION_PEDIDOS, pedido.pk)
                    return render(
                        request,
                        "pedidos/webpay_redirigir.html",
                        {"url": respuesta["url"], "token": respuesta["token"]},
                    )
    else:
        inicial = {}
        if request.user.is_authenticated:
            u = request.user
            inicial = {"nombre": u.nombre, "email": u.email, "telefono": u.telefono}
            direccion = u.direcciones.first()
            if direccion:
                inicial["direccion"] = str(direccion)
        form = CheckoutForm(initial=inicial)

    return render(
        request,
        "pedidos/checkout.html",
        {"form": form, "resumen": resumen, "costo_despacho": settings.COSTO_DESPACHO},
    )


def _fecha_transbank(texto):
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return timezone.now()


def _aprobar(pedido, respuesta):
    pedido.estado_pago = Pedido.EstadoPago.APROBADO
    pedido.estado_pedido = Pedido.Estado.PAGADO
    pedido.metodo_pago = "Webpay Plus — " + TIPOS_PAGO.get(respuesta.get("payment_type_code"), "Tarjeta")
    pedido.codigo_autorizacion = respuesta.get("authorization_code") or ""
    pedido.tarjeta_final = ((respuesta.get("card_detail") or {}).get("card_number") or "")[-4:]
    pedido.cuotas = respuesta.get("installments_number") or 0
    pedido.fecha_pago = _fecha_transbank(respuesta.get("transaction_date"))
    pedido.save()

    # El stock ya se descontó al reservar (stock.descontar): aquí solo se registra la venta.
    for d in pedido.detalles.all():
        HistorialInventario.objects.create(
            producto_id=d.producto_id,
            usuario=pedido.usuario,
            tipo_movimiento=HistorialInventario.TipoMovimiento.SALIDA,
            cantidad=d.cantidad,
            motivo=f"Venta web, pedido #{pedido.pk}",
        )

    MovimientoFinanciero.objects.create(
        tipo=MovimientoFinanciero.Tipo.INGRESO,
        categoria="Venta web",
        monto=pedido.total,
        descripcion=(
            f"Webpay Plus, orden {webpay.orden_de_compra(pedido)}, "
            f"autorización {pedido.codigo_autorizacion}"
        ),
        pedido=pedido,
        usuario=pedido.usuario,
    )


@transaction.atomic
def _cancelar(pedido, estado_pago):
    """Cancela el pedido y devuelve al stock lo reservado (una sola vez)."""
    stock.liberar(pedido)
    pedido.estado_pago = estado_pago
    pedido.estado_pedido = Pedido.Estado.CANCELADO
    pedido.save(update_fields=["estado_pago", "estado_pedido"])


@csrf_exempt  # Transbank vuelve desde su dominio: no trae token CSRF.
@never_cache
@require_http_methods(["GET", "POST"])
def webpay_retorno(request):
    """URL de retorno de Webpay. Casos (según la documentación de Transbank):
    - token_ws solo           → pago terminado: hay que confirmarlo (commit).
    - TBK_TOKEN (+ orden)     → la clienta anuló en el formulario de pago.
    - token_ws + TBK_TOKEN    → error en el formulario de pago.
    - solo TBK_ORDEN_COMPRA   → se agotó el tiempo (timeout) en Webpay.
    """
    datos = request.POST if request.method == "POST" else request.GET
    token_ws = datos.get("token_ws", "")
    tbk_token = datos.get("TBK_TOKEN", "")
    orden = datos.get("TBK_ORDEN_COMPRA", "")

    with transaction.atomic():
        if token_ws or tbk_token:
            pedido = (
                Pedido.objects.select_for_update()
                .filter(transaccion_id=token_ws or tbk_token)
                .exclude(transaccion_id="")
                .first()
            )
        else:
            # Timeout: no hay token, solo la orden. Se acepta solo si el pedido
            # se inició en esta misma sesión.
            pedido_id = webpay.pedido_id_desde_orden(orden)
            if pedido_id not in request.session.get(SESION_PEDIDOS, []):
                pedido_id = None
            pedido = Pedido.objects.select_for_update().filter(pk=pedido_id).first()

        if pedido is None:
            raise Http404("Transacción no encontrada.")

        # Un retorno repetido (recargar la página) no vuelve a confirmar.
        if (
            pedido.estado_pedido == Pedido.Estado.PENDIENTE
            and pedido.estado_pago == Pedido.EstadoPago.PENDIENTE
        ):
            if token_ws and not tbk_token and not pedido.stock_descontado:
                # Pedido creado antes de la reserva de stock: se descuenta ahora, ANTES
                # del commit. Si ya no alcanza, no se confirma y Transbank no cobra.
                try:
                    stock.reservar_pedido(pedido, solo_activos=False)
                except stock.StockInsuficiente:
                    log.warning("Pedido %s sin stock al volver de Webpay: no se confirma.", pedido.pk)
                    _cancelar(pedido, Pedido.EstadoPago.RECHAZADO)
                    return redirect("pedidos:resultado", pedido_id=pedido.pk)
            if token_ws and not tbk_token:
                try:
                    respuesta = webpay.confirmar(token_ws)
                except webpay.TransbankError as e:
                    log.warning("Webpay commit falló para pedido %s: %s", pedido.pk, e)
                    respuesta = {}
                if webpay.aprobado(respuesta, pedido):
                    _aprobar(pedido, respuesta)
                else:
                    _cancelar(pedido, Pedido.EstadoPago.RECHAZADO)
            else:
                # Anulado o timeout: no hubo cobro; el pago queda "pendiente"
                # y el pedido cancelado. Con token_ws + TBK_TOKEN fue un error.
                _cancelar(pedido, Pedido.EstadoPago.RECHAZADO if token_ws else Pedido.EstadoPago.PENDIENTE)

    return redirect("pedidos:resultado", pedido_id=pedido.pk)


@never_cache
@require_GET
def resultado_pago(request, pedido_id):
    """Comprobante del pago. Solo lo ve quien inició el pedido (o su dueña)."""
    pedido = get_object_or_404(Pedido.objects.prefetch_related("detalles__producto"), pk=pedido_id)
    es_suyo = pedido_id in request.session.get(SESION_PEDIDOS, []) or (
        request.user.is_authenticated and pedido.usuario_id == request.user.pk
    )
    if not es_suyo:
        raise Http404

    if pedido.estado_pago == Pedido.EstadoPago.APROBADO:
        iniciados = request.session.get(SESION_PEDIDOS, [])
        descontados = request.session.get(SESION_DESCONTADOS, [])
        if pedido.pk in iniciados and pedido.pk not in descontados:
            servicio.descontar_pedido(servicio.obtener_carrito(request), pedido)
            _recordar(request, SESION_DESCONTADOS, pedido.pk)

    return render(
        request,
        "pedidos/resultado.html",
        {"pedido": pedido, "orden": webpay.orden_de_compra(pedido)},
    )
