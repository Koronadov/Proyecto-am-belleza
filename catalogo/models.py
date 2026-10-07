"""Catálogo: categorías, productos, recomendaciones y auditoría de stock."""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Categoria(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    categoria = models.ForeignKey(
        Categoria, on_delete=models.PROTECT, related_name="productos"
    )
    nombre = models.CharField(max_length=200)
    descripcion = models.TextField(blank=True)
    # PROTECT evita borrar una categoría que todavía tiene productos.
    precio_costo = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(0)]
    )
    precio_venta = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(0)]
    )
    stock = models.PositiveIntegerField(default=0)
    imagen = models.ImageField(upload_to="productos/", blank=True, null=True)
    activo = models.BooleanField(default=True)

    recomendados = models.ManyToManyField(
        "self",
        through="Recomendacion",
        through_fields=("producto", "producto_recomendado"),
        symmetrical=False,
        related_name="recomendado_en",
        blank=True,
    )

    class Meta:
        verbose_name = "producto"
        verbose_name_plural = "productos"
        ordering = ["nombre"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(precio_venta__gte=0),
                name="producto_precio_venta_no_negativo",
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def disponible(self):
        """Visible en la tienda solo si está activo y queda stock."""
        return self.activo and self.stock > 0


class Recomendacion(models.Model):
    """Tabla puente producto → producto. El .sql no tenía PK ni unicidad; se agregan."""

    producto = models.ForeignKey(
        Producto, on_delete=models.CASCADE, related_name="recomendaciones_origen"
    )
    producto_recomendado = models.ForeignKey(
        Producto, on_delete=models.CASCADE, related_name="recomendaciones_destino"
    )

    class Meta:
        verbose_name = "recomendación"
        verbose_name_plural = "recomendaciones"
        constraints = [
            models.UniqueConstraint(
                fields=["producto", "producto_recomendado"],
                name="recomendacion_unica",
            ),
            models.CheckConstraint(
                condition=~models.Q(producto=models.F("producto_recomendado")),
                name="recomendacion_no_autorreferente",
            ),
        ]

    def __str__(self):
        return f"{self.producto} → {self.producto_recomendado}"


class HistorialInventario(models.Model):
    """Registro de cada cambio de stock, para auditar quién lo movió y por qué."""

    class TipoMovimiento(models.TextChoices):
        ENTRADA = "entrada", "Entrada"
        SALIDA = "salida", "Salida"
        AJUSTE = "ajuste", "Ajuste"

    producto = models.ForeignKey(
        Producto, on_delete=models.PROTECT, related_name="movimientos_inventario"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimientos_inventario",
    )
    tipo_movimiento = models.CharField(max_length=20, choices=TipoMovimiento)
    cantidad = models.IntegerField()
    fecha = models.DateTimeField(auto_now_add=True)
    motivo = models.TextField(blank=True)

    class Meta:
        verbose_name = "movimiento de inventario"
        verbose_name_plural = "historial de inventario"
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.get_tipo_movimiento_display()} {self.cantidad} × {self.producto}"
