from django import forms
from django.contrib import admin
from django.utils.html import format_html

from .models import Categoria, FotoProducto, HistorialInventario, Producto, Recomendacion
from .validators import (
    EXTENSIONES_IMAGEN,
    TAMANO_MAXIMO_IMAGEN_MB,
    normalizar_codigo_barras,
)

# Atributos para que el navegador filtre formatos y el JS de admin_imagenes.js
# avise antes de subir un archivo demasiado grande.
ATRIBUTOS_IMAGEN = {
    "accept": ",".join("." + ext for ext in EXTENSIONES_IMAGEN),
    "data-max-mb": str(TAMANO_MAXIMO_IMAGEN_MB),
}


def miniatura(imagen, alto=60):
    if not imagen:
        return "—"
    return format_html(
        '<img src="{}" alt="" style="height:{}px;border-radius:6px;object-fit:cover">',
        imagen.url,
        alto,
    )


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "seccion", "descripcion", "total_productos")
    list_filter = ("seccion",)
    search_fields = ("nombre",)

    @admin.display(description="productos")
    def total_productos(self, obj):
        return obj.productos.count()


class RecomendacionInline(admin.TabularInline):
    model = Recomendacion
    fk_name = "producto"
    extra = 1
    autocomplete_fields = ("producto_recomendado",)


class FotoProductoForm(forms.ModelForm):
    class Meta:
        model = FotoProducto
        fields = ("imagen", "descripcion", "orden")
        widgets = {"imagen": forms.ClearableFileInput(attrs=ATRIBUTOS_IMAGEN)}


class FotoProductoInline(admin.TabularInline):
    model = FotoProducto
    form = FotoProductoForm
    extra = 1
    fields = ("vista_previa", "imagen", "descripcion", "orden")
    readonly_fields = ("vista_previa",)

    @admin.display(description="vista previa")
    def vista_previa(self, obj):
        return miniatura(obj.imagen)


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = "__all__"
        widgets = {
            "imagen": forms.ClearableFileInput(attrs=ATRIBUTOS_IMAGEN),
            "codigo_barras": forms.TextInput(
                attrs={
                    "pattern": "[0-9A-Za-z\\-]{4,50}",
                    "title": "Números, letras y guiones (4 a 50 caracteres).",
                    "autocomplete": "off",
                }
            ),
        }

    def clean_codigo_barras(self):
        # Se normaliza antes de la validación de unicidad: " 780abc " == "780ABC".
        return normalizar_codigo_barras(self.cleaned_data.get("codigo_barras"))


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    form = ProductoForm
    list_display = (
        "foto",
        "nombre",
        "codigo_barras",
        "categoria",
        "precio_venta",
        "stock",
        "activo",
        "destacado",
    )
    list_display_links = ("foto", "nombre")
    list_filter = ("categoria__seccion", "categoria", "activo", "destacado")
    # "=codigo_barras" busca el código exacto (lo que entrega un lector de barras).
    search_fields = ("nombre", "descripcion", "=codigo_barras")
    search_help_text = "Busca por nombre, descripción o código de barras exacto."
    list_editable = ("precio_venta", "stock", "activo", "destacado")
    list_select_related = ("categoria",)
    fieldsets = (
        (None, {"fields": ("nombre", "categoria", "codigo_barras", "descripcion")}),
        ("Precio y stock", {"fields": ("precio_costo", "precio_venta", "stock")}),
        ("Foto principal", {"fields": ("vista_previa", "imagen")}),
        ("Publicación", {"fields": ("activo", "destacado")}),
    )
    readonly_fields = ("vista_previa",)
    inlines = [FotoProductoInline, RecomendacionInline]

    class Media:
        js = ("js/admin_imagenes.js",)

    @admin.display(description="")
    def foto(self, obj):
        return miniatura(obj.imagen, alto=40)

    @admin.display(description="vista previa")
    def vista_previa(self, obj):
        return miniatura(obj.imagen, alto=120)


@admin.register(HistorialInventario)
class HistorialInventarioAdmin(admin.ModelAdmin):
    list_display = ("producto", "tipo_movimiento", "cantidad", "usuario", "fecha")
    list_filter = ("tipo_movimiento", "fecha")
    search_fields = ("producto__nombre", "motivo")
    readonly_fields = ("fecha",)
