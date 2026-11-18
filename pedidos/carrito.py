"""Lógica del carrito persistente.

El carrito vive en la base de datos (tablas Carrito y DetalleCarrito):
- Cliente con sesión iniciada → carrito asociado a su usuario.
- Invitado → carrito asociado a un token aleatorio guardado en su sesión de Django.
Al iniciar sesión, el carrito de invitado se fusiona con el del usuario.

DetalleCarrito tiene unicidad (carrito, producto): cada producto ocupa UNA línea
con su cantidad, nunca líneas repetidas.
"""

import secrets

from django.db import transaction

from catalogo.views import pesos

from .models import Carrito, DetalleCarrito

CLAVE_SESION = "carrito_token"
CANTIDAD_MAXIMA = 99


def _token_invitado(request, crear):
    token = request.session.get(CLAVE_SESION)
    if not token and crear:
        token = secrets.token_urlsafe(24)
        request.session[CLAVE_SESION] = token
    return token


def obtener_carrito(request, crear=False):
    if request.user.is_authenticated:
        carrito = Carrito.objects.filter(usuario=request.user).first()
        if carrito is None and crear:
            carrito = Carrito.objects.create(usuario=request.user)
        return carrito

    token = _token_invitado(request, crear)
    if not token:
        return None
    carrito = Carrito.objects.filter(usuario=None, token_sesion=token).first()
    if carrito is None and crear:
        carrito = Carrito.objects.create(token_sesion=token)
    return carrito


def tope(producto):
    """Máximo que se puede tener de un producto: su stock (y nunca más de 99)."""
    return min(producto.stock, CANTIDAD_MAXIMA)


def sincronizar(carrito):
    """Quita productos desactivados o sin stock y ajusta cantidades al stock actual."""
    for detalle in carrito.detalles.select_related("producto"):
        maximo = tope(detalle.producto) if detalle.producto.activo else 0
        if maximo <= 0:
            detalle.delete()
        elif detalle.cantidad > maximo:
            detalle.cantidad = maximo
            detalle.save(update_fields=["cantidad"])


def resumen(carrito):
    """Contenido del carrito con subtotales y total calculados en el servidor."""
    if carrito is None:
        return {"items": [], "total": 0, "unidades": 0}
    sincronizar(carrito)
    items = []
    for d in carrito.detalles.select_related("producto").order_by("id"):
        p = d.producto
        precio = pesos(p.precio_venta)
        items.append(
            {
                "producto_id": p.pk,
                "nombre": p.nombre,
                "precio": precio,
                "cantidad": d.cantidad,
                "subtotal": precio * d.cantidad,
                "maximo": tope(p),
                "foto": p.imagen.url if p.imagen else "",
            }
        )
    return {
        "items": items,
        "total": sum(i["subtotal"] for i in items),
        "unidades": sum(i["cantidad"] for i in items),
    }


@transaction.atomic
def fijar_cantidad(carrito, producto, cantidad):
    """Deja el producto con `cantidad` unidades; 0 lo quita del carrito."""
    if cantidad <= 0:
        DetalleCarrito.objects.filter(carrito=carrito, producto=producto).delete()
        return
    detalle, _ = DetalleCarrito.objects.select_for_update().get_or_create(
        carrito=carrito, producto=producto, defaults={"cantidad": cantidad}
    )
    if detalle.cantidad != cantidad:
        detalle.cantidad = cantidad
        detalle.save(update_fields=["cantidad"])


@transaction.atomic
def fusionar_carrito_invitado(request, usuario):
    """Pasa lo que el invitado agregó antes de iniciar sesión a su carrito de usuario."""
    token = request.session.pop(CLAVE_SESION, None)
    if not token:
        return
    invitado = Carrito.objects.filter(usuario=None, token_sesion=token).first()
    if invitado is None:
        return
    propio = Carrito.objects.filter(usuario=usuario).first()
    if propio is None:
        invitado.usuario = usuario
        invitado.token_sesion = ""
        invitado.save(update_fields=["usuario", "token_sesion"])
        return
    for d in invitado.detalles.select_related("producto"):
        actual = propio.detalles.filter(producto=d.producto).first()
        total = min((actual.cantidad if actual else 0) + d.cantidad, tope(d.producto))
        fijar_cantidad(propio, d.producto, total)
    invitado.delete()


@transaction.atomic
def descontar_pedido(carrito, pedido):
    """Tras un pago aprobado, saca del carrito las unidades que se compraron
    (si la clienta agregó algo más mientras pagaba, eso se conserva)."""
    if carrito is None:
        return
    for d in pedido.detalles.all():
        actual = carrito.detalles.filter(producto_id=d.producto_id).first()
        if actual:
            fijar_cantidad(carrito, d.producto, actual.cantidad - d.cantidad)
