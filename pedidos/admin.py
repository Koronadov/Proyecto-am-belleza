from django.contrib import admin

from .models import Carrito, DetalleCarrito, DetallePedido, MovimientoFinanciero, Pedido


class DetallePedidoInline(admin.TabularInline):
    model = DetallePedido
    extra = 0
    autocomplete_fields = ("producto",)


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "nombre_comprador",
        "fecha_pedido",
        "total",
        "metodo_envio",
        "estado_pedido",
        "estado_pago",
    )
    list_filter = ("estado_pedido", "estado_pago", "metodo_envio", "fecha_pedido")
    search_fields = ("id", "nombre_comprador", "email_comprador", "transaccion_id")
    date_hierarchy = "fecha_pedido"
    inlines = [DetallePedidoInline]
    readonly_fields = ("fecha_pedido",)


class DetalleCarritoInline(admin.TabularInline):
    model = DetalleCarrito
    extra = 0


@admin.register(Carrito)
class CarritoAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario", "token_sesion", "fecha_creacion")
    search_fields = ("usuario__email", "token_sesion")
    inlines = [DetalleCarritoInline]


@admin.register(MovimientoFinanciero)
class MovimientoFinancieroAdmin(admin.ModelAdmin):
    list_display = ("fecha", "tipo", "categoria", "monto", "pedido")
    list_filter = ("tipo", "fecha")
    search_fields = ("categoria", "descripcion")
