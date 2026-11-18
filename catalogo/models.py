"""Catálogo: categorías, productos, recomendaciones y auditoría de stock."""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from .validators import (
    VALIDADORES_IMAGEN,
    normalizar_codigo_barras,
    validar_codigo_barras,
)


class Categoria(models.Model):
    """Subcategoría de la tienda (Shampoo, Labiales…). La sección es la pestaña
    principal del menú (Capilar, Rostro, Cuerpo)."""

    class Seccion(models.TextChoices):
        CAPILAR = "capilar", "Capilar"
        ROSTRO = "rostro", "Belleza · Rostro"
        CUERPO = "cuerpo", "Belleza · Cuerpo"

    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=255, blank=True)
    seccion = models.CharField(
        "sección", max_length=20, choices=Seccion, default=Seccion.CAPILAR
    )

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
    # NULL = producto sin código (compatibilidad con los ya existentes). La unicidad
    # en PostgreSQL ignora los NULL, así que varios productos pueden no tener código.
    codigo_barras = models.CharField(
        "código de barras",
        max_length=50,
        unique=True,
        null=True,
        blank=True,
        validators=[validar_codigo_barras],
        help_text="EAN/UPC u otro código del envase. Debe ser único.",
    )
    imagen = models.ImageField(
        "foto principal",
        upload_to="productos/",
        blank=True,
        null=True,
        validators=VALIDADORES_IMAGEN,
        help_text="JPG, PNG o WEBP, máximo 5 MB.",
    )
    activo = models.BooleanField(default=True)
    destacado = models.BooleanField(
        default=False, help_text="Aparece en el carrusel de la portada."
    )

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

    def clean(self):
        super().clean()
        self.codigo_barras = normalizar_codigo_barras(self.codigo_barras)

    def save(self, *args, **kwargs):
        self.codigo_barras = normalizar_codigo_barras(self.codigo_barras)
        super().save(*args, **kwargs)

    @property
    def disponible(self):
        """Visible en la tienda solo si está activo y queda stock."""
        return self.activo and self.stock > 0


class FotoProducto(models.Model):
    """Fotos adicionales de la galería del producto (la principal es Producto.imagen)."""

    producto = models.ForeignKey(
        Producto, on_delete=models.CASCADE, related_name="fotos"
    )
    imagen = models.ImageField(
        upload_to="productos/galeria/",
        validators=VALIDADORES_IMAGEN,
        help_text="JPG, PNG o WEBP, máximo 5 MB.",
    )
    descripcion = models.CharField(
        "texto alternativo", max_length=150, blank=True,
        help_text="Describe la foto (accesibilidad).",
    )
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "foto de producto"
        verbose_name_plural = "fotos de productos"
        ordering = ["orden", "id"]

    def __str__(self):
        return f"Foto de {self.producto}"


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


# ---------------------------------------------------------------------------
# Limpieza de archivos: al borrar o reemplazar una foto se elimina del disco.
# ---------------------------------------------------------------------------
def _borrar_archivo(archivo):
    if archivo and archivo.name:
        archivo.storage.delete(archivo.name)


@receiver(post_delete, sender=FotoProducto)
def _foto_borrada(sender, instance, **kwargs):
    _borrar_archivo(instance.imagen)


@receiver(post_delete, sender=Producto)
def _producto_borrado(sender, instance, **kwargs):
    _borrar_archivo(instance.imagen)


@receiver(pre_save, sender=FotoProducto)
@receiver(pre_save, sender=Producto)
def _foto_reemplazada(sender, instance, **kwargs):
    if not instance.pk:
        return
    anterior = sender.objects.filter(pk=instance.pk).values_list("imagen", flat=True).first()
    if anterior and anterior != (instance.imagen.name if instance.imagen else None):
        instance.imagen.storage.delete(anterior)
