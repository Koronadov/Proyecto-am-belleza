"""Reserva de stock de los pedidos web (evita vender la misma unidad dos veces).

- Al crear el pedido, sus unidades se descuentan de Producto.stock con un UPDATE
  condicional (stock >= cantidad). Es una sola sentencia atómica: en PostgreSQL bloquea
  la fila y vuelve a evaluar la condición; en SQLite las escrituras van en serie. Dos
  compras simultáneas de la última unidad no pueden pasar ambas y el stock nunca queda
  negativo.
- Si el pago no se concreta (rechazo, anulación, timeout, reserva vencida o pedido
  eliminado), las unidades vuelven al stock.
- Pedido.stock_descontado indica si el pedido tiene unidades descontadas; cambiarlo
  con un UPDATE condicional hace que liberar dos veces sea imposible.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from catalogo.models import Producto

from .models import Pedido


class StockInsuficiente(Exception):
    def __init__(self, nombre):
        super().__init__(nombre)
        self.nombre = nombre


def descontar(lineas, solo_activos=True):
    """Descuenta del stock cada línea (producto_id, cantidad, nombre). Si alguna no
    alcanza, lanza StockInsuficiente y no descuenta nada (todo o nada)."""
    with transaction.atomic():
        # Orden fijo por producto: dos compras con los mismos productos no se bloquean
        # mutuamente (deadlock) en PostgreSQL.
        for producto_id, cantidad, nombre in sorted(lineas, key=lambda linea: linea[0]):
            filtro = {"pk": producto_id, "stock__gte": cantidad}
            if solo_activos:
                filtro["activo"] = True
            if not Producto.objects.filter(**filtro).update(stock=F("stock") - cantidad):
                raise StockInsuficiente(nombre)


def lineas_de(detalles):
    return [(d.producto_id, d.cantidad, d.producto.nombre) for d in detalles]


def reservar_pedido(pedido, solo_activos=True):
    """Descuenta las unidades de un pedido que aún no las tiene descontadas."""
    with transaction.atomic():
        if not Pedido.objects.filter(pk=pedido.pk, stock_descontado=False).update(stock_descontado=True):
            return
        descontar(lineas_de(pedido.detalles.select_related("producto")), solo_activos)
        pedido.stock_descontado = True


def liberar(pedido):
    """Devuelve al stock las unidades del pedido, una sola vez."""
    with transaction.atomic():
        if not Pedido.objects.filter(pk=pedido.pk, stock_descontado=True).update(stock_descontado=False):
            pedido.stock_descontado = False
            return
        for producto_id, cantidad in (
            pedido.detalles.order_by("producto_id").values_list("producto_id", "cantidad")
        ):
            Producto.objects.filter(pk=producto_id).update(stock=F("stock") + cantidad)
        pedido.stock_descontado = False


def liberar_vencidas():
    """Cancela los pedidos sin pago con la reserva vencida y devuelve su stock.

    Usa el mismo plazo que el panel para eliminar pedidos sin pago: pasado ese tiempo
    la clienta ya no está pagando. Si igual volviera de Webpay, el pedido ya no está
    pendiente y no se confirma (commit), así que Transbank no realiza el cobro.
    Devuelve cuántos pedidos se cancelaron."""
    limite = timezone.now() - timedelta(minutes=Pedido.MINUTOS_ANTES_DE_ELIMINAR)
    cancelados = 0
    ids = Pedido.objects.filter(
        stock_descontado=True,
        estado_pedido=Pedido.Estado.PENDIENTE,
        estado_pago=Pedido.EstadoPago.PENDIENTE,
        fecha_pedido__lte=limite,
    ).values_list("pk", flat=True)
    for pk in list(ids):
        with transaction.atomic():
            pedido = (
                Pedido.objects.select_for_update()
                .filter(pk=pk, estado_pedido=Pedido.Estado.PENDIENTE, estado_pago=Pedido.EstadoPago.PENDIENTE)
                .first()
            )
            if pedido is None:
                continue
            liberar(pedido)
            pedido.estado_pedido = Pedido.Estado.CANCELADO
            pedido.save(update_fields=["estado_pedido"])
            cancelados += 1
    return cancelados
