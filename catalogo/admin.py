from django.contrib import admin

from .models import Categoria, HistorialInventario, Producto, Recomendacion


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "descripcion", "total_productos")
    search_fields = ("nombre",)

    @admin.display(description="productos")
    def total_productos(self, obj):
        return obj.productos.count()


class RecomendacionInline(admin.TabularInline):
    model = Recomendacion
    fk_name = "producto"
    extra = 1
    autocomplete_fields = ("producto_recomendado",)


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "categoria", "precio_venta", "stock", "activo")
    list_filter = ("categoria", "activo")
    search_fields = ("nombre", "descripcion")
    list_editable = ("precio_venta", "stock", "activo")
    list_select_related = ("categoria",)
    inlines = [RecomendacionInline]


@admin.register(HistorialInventario)
class HistorialInventarioAdmin(admin.ModelAdmin):
    list_display = ("producto", "tipo_movimiento", "cantidad", "usuario", "fecha")
    list_filter = ("tipo_movimiento", "fecha")
    search_fields = ("producto__nombre", "motivo")
    readonly_fields = ("fecha",)
