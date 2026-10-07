"""Pedidos: carrito (con y sin registro), pedidos y movimientos financieros."""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from catalogo.models import Producto


class Carrito(models.Model):
    """Carrito de un cliente registrado (usuario) o de un invitado (token_sesion)."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="carritos",
    )
    token_sesion = models.CharField(max_length=100, blank=True, db_index=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "carrito"
        verbose_name_plural = "carritos"
        ordering = ["-fecha_creacion"]

    def __str__(self):
        dueno = self.usuario.email if self.usuario else f"invitado {self.token_sesion}"
        return f"Carrito #{self.pk} ({dueno})"


class DetalleCarrito(models.Model):
    carrito = models.ForeignKey(
        Carrito, on_delete=models.CASCADE, related_name="detalles"
    )
    producto = models.ForeignKey(
        Producto, on_delete=models.CASCADE, related_name="en_carritos"
    )
    cantidad = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "detalle de carrito"
        verbose_name_plural = "detalles de carrito"
        constraints = [
            models.UniqueConstraint(
                fields=["carrito", "producto"], name="producto_unico_por_carrito"
            ),
        ]

    def __str__(self):
        return f"{self.cantidad} × {self.producto}"


class Pedido(models.Model):
    """usuario queda nulo en las compras sin registro; ahí valen los campos _comprador."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PAGADO = "pagado", "Pagado"
        PREPARANDO = "preparando", "Preparando"
        ENVIADO = "enviado", "Enviado"
        ENTREGADO = "entregado", "Entregado"
        CANCELADO = "cancelado", "Cancelado"

    class MetodoEnvio(models.TextChoices):
        RETIRO = "retiro", "Retiro en tienda"
        DESPACHO = "despacho", "Despacho a domicilio"

    class EstadoPago(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"
        REEMBOLSADO = "reembolsado", "Reembolsado"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pedidos",
    )
    nombre_comprador = models.CharField(max_length=150)
    email_comprador = models.EmailField()
    telefono_comprador = models.CharField(max_length=20, blank=True)
    direccion_envio = models.CharField(max_length=255, blank=True)
    fecha_pedido = models.DateTimeField(auto_now_add=True)

    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    costo_envio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    estado_pedido = models.CharField(
        max_length=20, choices=Estado, default=Estado.PENDIENTE
    )
    metodo_envio = models.CharField(max_length=20, choices=MetodoEnvio)
    metodo_pago = models.CharField(max_length=50, blank=True)
    estado_pago = models.CharField(
        max_length=20, choices=EstadoPago, default=EstadoPago.PENDIENTE
    )
    transaccion_id = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering = ["-fecha_pedido"]

    def __str__(self):
        return f"Pedido #{self.pk} — {self.nombre_comprador}"


class DetallePedido(models.Model):
    """Congela precio y costo al momento de la compra: el histórico no cambia
    si después se edita el producto."""

    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name="detalles"
    )
    producto = models.ForeignKey(
        Producto, on_delete=models.PROTECT, related_name="en_pedidos"
    )
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        verbose_name = "detalle de pedido"
        verbose_name_plural = "detalles de pedido"

    def __str__(self):
        return f"{self.cantidad} × {self.producto} (pedido #{self.pedido_id})"


class MovimientoFinanciero(models.Model):
    """Ingresos y egresos. En el .sql la FK con Pedidos estaba invertida; aquí
    el movimiento apunta al pedido, que es el sentido correcto."""

    class Tipo(models.TextChoices):
        INGRESO = "ingreso", "Ingreso"
        EGRESO = "egreso", "Egreso"

    tipo = models.CharField(max_length=20, choices=Tipo)
    categoria = models.CharField(max_length=100, blank=True)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    descripcion = models.TextField(blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    pedido = models.ForeignKey(
        Pedido,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimientos",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimientos_financieros",
    )

    class Meta:
        verbose_name = "movimiento financiero"
        verbose_name_plural = "movimientos financieros"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.get_tipo_display()} ${self.monto} — {self.categoria}"
