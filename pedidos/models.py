"""Pedidos: carrito (con y sin registro), pedidos y movimientos financieros."""

from datetime import timedelta

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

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
        LISTO = "listo", "Listo para entregar"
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
    transaccion_id = models.CharField(max_length=100, blank=True, db_index=True)
    # session_id que se envía a Transbank: aleatorio y propio del pedido. Nunca la
    # clave de sesión de Django (esa es la credencial de la cookie de la clienta).
    sesion_pago = models.CharField(max_length=61, blank=True)
    # True mientras las unidades del pedido están descontadas de Producto.stock:
    # se reservan al crear el pedido y se devuelven si el pago no se concreta.
    stock_descontado = models.BooleanField(default=False)
    # Comprobante de Webpay (se llenan solo cuando el pago queda aprobado).
    codigo_autorizacion = models.CharField("código de autorización", max_length=20, blank=True)
    tarjeta_final = models.CharField("últimos dígitos de la tarjeta", max_length=4, blank=True)
    cuotas = models.PositiveSmallIntegerField(default=0)
    fecha_pago = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering = ["-fecha_pedido"]

    def __str__(self):
        return f"Pedido #{self.pk} — {self.nombre_comprador}"

    # Pedidos sin cobro (pago pendiente o rechazado) se pueden eliminar desde el panel,
    # pero solo pasado este tiempo: antes la clienta podría estar pagando en Webpay
    # y, si se borra, Transbank cobraría un pedido que ya no existe.
    MINUTOS_ANTES_DE_ELIMINAR = 30
    PAGOS_ELIMINABLES = (EstadoPago.PENDIENTE, EstadoPago.RECHAZADO)

    @classmethod
    def eliminables(cls, queryset=None):
        limite = timezone.now() - timedelta(minutes=cls.MINUTOS_ANTES_DE_ELIMINAR)
        qs = cls.objects.all() if queryset is None else queryset
        return qs.filter(estado_pago__in=cls.PAGOS_ELIMINABLES, fecha_pedido__lte=limite)

    @property
    def se_puede_eliminar(self):
        limite = timezone.now() - timedelta(minutes=self.MINUTOS_ANTES_DE_ELIMINAR)
        return (
            self.pk is not None
            and self.estado_pago in self.PAGOS_ELIMINABLES
            and self.fecha_pedido is not None
            and self.fecha_pedido <= limite
        )

    # Estados que se ajustan solos al marcar productos como «Listo».
    ESTADOS_EN_PREPARACION = (Estado.PAGADO, Estado.PREPARANDO, Estado.LISTO)

    @property
    def siguiente_estado_entrega(self):
        """Paso de entrega que toca ahora (botón de la lista del panel), o None.
        Solo pedidos con pago aprobado. Retiro en tienda: → Entregado.
        Despacho: → Enviado → Entregado."""
        if self.estado_pago != self.EstadoPago.APROBADO:
            return None
        if self.estado_pedido in self.ESTADOS_EN_PREPARACION:
            if self.metodo_envio == self.MetodoEnvio.RETIRO:
                return self.Estado.ENTREGADO
            return self.Estado.ENVIADO
        if self.estado_pedido == self.Estado.ENVIADO and self.metodo_envio == self.MetodoEnvio.DESPACHO:
            return self.Estado.ENTREGADO
        return None

    def actualizar_estado_preparacion(self):
        """Ninguno listo → Pagado; algunos → Preparando; todos → Listo para entregar.
        Solo en pedidos pagados que aún no salen (no toca Enviado/Entregado/Cancelado)."""
        if (
            self.estado_pago != self.EstadoPago.APROBADO
            or self.estado_pedido not in self.ESTADOS_EN_PREPARACION
        ):
            return False
        total = self.detalles.count()
        listos = self.detalles.filter(preparado=True).count()
        if listos == 0:
            nuevo = self.Estado.PAGADO
        elif listos < total:
            nuevo = self.Estado.PREPARANDO
        else:
            nuevo = self.Estado.LISTO
        if nuevo == self.estado_pedido:
            return False
        self.estado_pedido = nuevo
        self.save(update_fields=["estado_pedido"])
        return True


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
    # Lo marca el personal al preparar el pedido (botón «Listo» del panel).
    preparado = models.BooleanField("listo", default=False)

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


@receiver(pre_delete, sender=Pedido)
def _pedido_eliminado(sender, instance, **kwargs):
    """Un pedido sin pago que se elimina (panel) devuelve el stock que tenía reservado.
    También se ejecuta con queryset.delete() (acción «Eliminar pedidos sin pago»)."""
    if instance.stock_descontado and instance.estado_pago != Pedido.EstadoPago.APROBADO:
        from .stock import liberar

        liberar(instance)
