import json

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.templatetags.static import static
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import stock
from .models import Carrito, DetalleCarrito, DetallePedido, MovimientoFinanciero, Pedido


class PedidoForm(forms.ModelForm):
    """Transiciones permitidas desde el panel (B3). El pago lo decide Webpay: aquí solo
    se puede marcar como reembolsado un pago aprobado, y un pedido sin pago aprobado
    solo puede quedar pendiente o cancelado (no se despacha sin cobro)."""

    class Meta:
        model = Pedido
        fields = ("estado_pedido", "estado_pago")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "estado_pedido" in self.fields:
            self.fields["estado_pedido"].help_text = (
                "Pagado → Preparando → Listo se ajusta solo con «Ver productos». "
                "Desde aquí puedes marcar Enviado, Entregado o Cancelado."
            )

    def clean(self):
        datos = super().clean()
        antes_pago = self.instance.estado_pago
        pago = datos.get("estado_pago", antes_pago)
        pedido = datos.get("estado_pedido", self.instance.estado_pedido)
        if pago != antes_pago and not (
            antes_pago == Pedido.EstadoPago.APROBADO and pago == Pedido.EstadoPago.REEMBOLSADO
        ):
            self.add_error("estado_pago", "El estado del pago lo registra Webpay. Desde el panel "
                                          "solo se puede marcar como reembolsado un pago aprobado.")
        pagado = pago in (Pedido.EstadoPago.APROBADO, Pedido.EstadoPago.REEMBOLSADO)
        if not pagado and pedido not in (Pedido.Estado.PENDIENTE, Pedido.Estado.CANCELADO):
            self.add_error("estado_pedido", "Un pedido sin pago aprobado solo puede quedar "
                                            "pendiente o cancelado.")
        return datos


def _pesos(valor):
    return "$" + f"{int(round(valor or 0)):,}".replace(",", ".")


class PorGuardarFilter(admin.SimpleListFilter):
    """Pedidos pagados a los que aún les falta guardar (marcar «Listo») algún producto."""

    title = "productos por guardar"
    parameter_name = "por_guardar"

    def lookups(self, request, model_admin):
        return [("si", "Faltan productos por guardar")]

    def queryset(self, request, queryset):
        if self.value() == "si":
            return queryset.filter(
                estado_pago=Pedido.EstadoPago.APROBADO,
                estado_pedido__in=Pedido.ESTADOS_EN_PREPARACION,
                detalles__preparado=False,
            ).distinct()
        return queryset


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    """Consulta de pedidos. No se crean desde el panel; solo se avanza su estado
    (pedido y pago). Solo se pueden eliminar los que no tuvieron cobro (pago pendiente
    o rechazado) y con más de 30 minutos (Pedido.se_puede_eliminar): uno a uno desde
    la ficha o varios con la acción «Eliminar pedidos sin pago» de la lista.

    Los productos se ven con el botón «Ver productos» (en la lista y en la ficha):
    abre una ventana con nombre, código de barras, cantidad y un botón «Listo» por
    producto para ir marcando lo que ya se preparó (static/js/admin_pedidos.js)."""

    list_display = (
        "id",
        "fecha_pedido",
        "nombre_comprador",
        "productos",
        "unidades",
        "total_clp",
        "metodo_envio",
        "estado_pedido",
        "estado_pago",
        "accion_entrega",
    )
    list_display_links = ("id", "nombre_comprador")
    list_filter = (PorGuardarFilter, "estado_pedido", "estado_pago", "metodo_envio", "fecha_pedido")
    search_fields = ("=id", "nombre_comprador", "email_comprador", "transaccion_id", "codigo_autorizacion")
    date_hierarchy = "fecha_pedido"
    fieldsets = (
        ("Pedido", {"fields": ("id", "fecha_pedido", "estado_pedido", "estado_pago", "productos")}),
        ("Cliente", {"fields": ("cliente", "nombre_comprador", "email_comprador", "telefono_comprador")}),
        ("Entrega", {"fields": ("metodo_envio", "direccion_entrega")}),
        ("Montos", {"fields": ("subtotal", "costo_envio", "total")}),
        ("Pago Webpay", {"fields": ("metodo_pago", "transaccion_id", "codigo_autorizacion", "tarjeta_final", "cuotas", "fecha_pago")}),
    )
    readonly_fields = (
        "productos",
        "id",
        "fecha_pedido",
        "cliente",
        "nombre_comprador",
        "email_comprador",
        "telefono_comprador",
        "metodo_envio",
        "direccion_entrega",
        "subtotal",
        "costo_envio",
        "total",
        "metodo_pago",
        "transaccion_id",
        "codigo_autorizacion",
        "tarjeta_final",
        "cuotas",
        "fecha_pago",
    )

    form = PedidoForm

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Cancelar a mano un pedido sin pago devuelve su reserva de stock (M2).
        if obj.estado_pedido == Pedido.Estado.CANCELADO and obj.estado_pago != Pedido.EstadoPago.APROBADO:
            stock.liberar(obj)

    actions = ["eliminar_sin_pago"]

    def has_delete_permission(self, request, obj=None):
        # Sin obj (acción masiva de Django «Eliminar seleccionados») queda desactivado:
        # se usa «eliminar_sin_pago», que filtra los que sí se pueden borrar.
        if obj is None or not obj.se_puede_eliminar:
            return False
        return super().has_delete_permission(request, obj)

    def has_eliminar_permission(self, request):
        return super().has_delete_permission(request)

    @admin.action(
        description="Eliminar pedidos sin pago (pendiente o rechazado)",
        permissions=["eliminar"],
    )
    def eliminar_sin_pago(self, request, queryset):
        eliminables = Pedido.eliminables(queryset)
        saltados = queryset.count() - eliminables.count()
        aviso_saltados = (
            f"{saltados} pedido(s) no se eliminaron: tienen el pago aprobado o reembolsado, "
            f"o se crearon hace menos de {Pedido.MINUTOS_ANTES_DE_ELIMINAR} minutos."
        )
        if not eliminables.exists():
            self.message_user(request, aviso_saltados, messages.WARNING)
            return None

        if request.POST.get("confirmado") == "si":
            total = eliminables.count()
            for pedido in eliminables:
                self.log_deletion(request, pedido, str(pedido))
            eliminables.delete()
            self.message_user(request, f"Se eliminaron {total} pedido(s) sin pago.", messages.SUCCESS)
            if saltados:
                self.message_user(request, aviso_saltados, messages.WARNING)
            return None

        # Primera vez: pantalla de confirmación con la lista de lo que se borrará.
        return TemplateResponse(request, "admin/pedidos/confirmar_eliminar.html", {
            **self.admin_site.each_context(request),
            "title": "¿Eliminar estos pedidos?",
            "opts": self.model._meta,
            "pedidos": eliminables.order_by("-fecha_pedido"),
            "saltados": saltados,
            "minutos": Pedido.MINUTOS_ANTES_DE_ELIMINAR,
            "seleccion": request.POST.getlist(admin.helpers.ACTION_CHECKBOX_NAME),
            "accion": "eliminar_sin_pago",
            "checkbox": admin.helpers.ACTION_CHECKBOX_NAME,
        })

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                _unidades=Sum("detalles__cantidad"),
                _lineas=Count("detalles", distinct=True),
                _listos=Count("detalles", filter=Q(detalles__preparado=True), distinct=True),
            )
        )

    class Media:
        # ?v= obliga al navegador a descargar la versión nueva tras cada cambio.
        js = (static("js/admin_pedidos.js") + "?v=2",)

    @admin.display(description="productos")
    def productos(self, obj):
        if obj.pk is None:
            return "—"
        listos = getattr(obj, "_listos", None)
        lineas = getattr(obj, "_lineas", None)
        if lineas is None:
            lineas = obj.detalles.count()
            listos = obj.detalles.filter(preparado=True).count()
        return format_html(
            '<button type="button" class="btn-productos" data-url="{}">Ver productos</button>'
            ' <small class="progreso-listos{}">{}/{} listos</small>',
            reverse("admin:pedidos_pedido_productos", args=[obj.pk]),
            " completo" if lineas and listos == lineas else "",
            listos,
            lineas,
        )

    # --- Ventana «Ver productos»: datos y botón «Listo» ---------------------------
    def get_urls(self):
        propias = [
            path(
                "<int:pk>/productos/",
                self.admin_site.admin_view(self.productos_json),
                name="pedidos_pedido_productos",
            ),
            path(
                "<int:pk>/productos/<int:detalle_id>/listo/",
                self.admin_site.admin_view(self.marcar_listo),
                name="pedidos_pedido_marcar_listo",
            ),
            path(
                "<int:pk>/avanzar/",
                self.admin_site.admin_view(self.avanzar_entrega),
                name="pedidos_pedido_avanzar",
            ),
        ]
        return propias + super().get_urls()

    def _detalle_a_dict(self, d):
        return {
            "id": d.pk,
            "nombre": d.producto.nombre,
            "codigo_barras": d.producto.codigo_barras or "",
            "cantidad": d.cantidad,
            "listo": d.preparado,
            "url_listo": reverse("admin:pedidos_pedido_marcar_listo", args=[d.pedido_id, d.pk]),
        }

    def productos_json(self, request, pk):
        pedido = get_object_or_404(Pedido, pk=pk)
        if not self.has_view_permission(request, pedido):
            raise PermissionDenied
        return require_GET(lambda r: JsonResponse({
            "pedido": pedido.pk,
            "comprador": pedido.nombre_comprador,
            "puede_marcar": self.has_change_permission(request, pedido),
            "items": [
                self._detalle_a_dict(d)
                for d in pedido.detalles.select_related("producto").order_by("pk")
            ],
        }))(request)

    def marcar_listo(self, request, pk, detalle_id):
        """POST {"listo": true|false}. false sirve para deshacer si fue un error."""
        detalle = get_object_or_404(DetallePedido.objects.select_related("producto"), pk=detalle_id, pedido_id=pk)
        if not self.has_change_permission(request, detalle.pedido):
            raise PermissionDenied

        def vista(r):
            try:
                listo = json.loads(r.body or b"{}").get("listo")
            except (ValueError, AttributeError):
                listo = None
            if not isinstance(listo, bool):
                return JsonResponse({"error": "Solicitud inválida."}, status=400)
            detalle.preparado = listo
            detalle.save(update_fields=["preparado"])
            pedido = detalle.pedido
            pedido.actualizar_estado_preparacion()
            return JsonResponse({
                **self._detalle_a_dict(detalle),
                "estado_pedido": pedido.estado_pedido,
                "estado_pedido_texto": pedido.get_estado_pedido_display(),
            })

        return require_POST(vista)(request)

    # --- Botón de entrega en la lista («Marcar entregado» / «Marcar enviado») -------
    @admin.display(description="entrega")
    def accion_entrega(self, obj):
        """Un solo botón según el método de envío: retiro en tienda → Entregado;
        despacho → Enviado y luego Entregado. Pide confirmación (js/admin_pedidos.js)."""
        destino = obj.siguiente_estado_entrega
        if destino is None:
            return "—"
        nombre = Pedido.Estado(destino).label
        if obj.metodo_envio == Pedido.MetodoEnvio.RETIRO:
            detalle = "Hazlo solo cuando la clienta ya retiró sus productos en la tienda."
        elif destino == Pedido.Estado.ENVIADO:
            detalle = "Hazlo solo cuando el pedido ya salió a despacho."
        else:
            detalle = "Hazlo solo cuando la clienta ya recibió el pedido en su domicilio."
        lineas = getattr(obj, "_lineas", None)
        listos = getattr(obj, "_listos", None)
        if lineas is None:
            lineas = obj.detalles.count()
            listos = obj.detalles.filter(preparado=True).count()
        faltan = (lineas or 0) - (listos or 0)
        alerta = (
            f"Ojo: aún faltan {faltan} de {lineas} productos por marcar como listos."
            if obj.estado_pedido in Pedido.ESTADOS_EN_PREPARACION and faltan > 0 else ""
        )
        return format_html(
            '<button type="button" class="btn-avanzar" data-url="{}" data-estado="{}" '
            'data-nombre="{}" data-pregunta="{}" data-detalle="{}" data-alerta="{}">Marcar {}</button>',
            reverse("admin:pedidos_pedido_avanzar", args=[obj.pk]),
            destino,
            nombre,
            f"¿Seguro que quieres marcar el pedido #{obj.pk} de {obj.nombre_comprador} como «{nombre}»?",
            detalle,
            alerta,
            nombre.lower(),
        )

    def avanzar_entrega(self, request, pk):
        """POST estado=<destino>. Solo aplica si coincide con el paso que corresponde
        ahora (evita dobles clics o una lista desactualizada)."""
        pedido = get_object_or_404(Pedido, pk=pk)
        if not self.has_change_permission(request, pedido):
            raise PermissionDenied

        def vista(r):
            volver = r.POST.get("volver", "")
            if not url_has_allowed_host_and_scheme(volver, allowed_hosts={r.get_host()},
                                                   require_https=r.is_secure()):
                volver = reverse("admin:pedidos_pedido_changelist")
            destino = pedido.siguiente_estado_entrega
            if destino is None or r.POST.get("estado") != destino:
                self.message_user(r, f"El pedido #{pedido.pk} ya cambió de estado o no se puede "
                                     "avanzar. Revisa la lista actualizada.", messages.WARNING)
                return redirect(volver)
            pedido.estado_pedido = destino
            pedido.save(update_fields=["estado_pedido"])
            self.log_change(r, pedido, [{"changed": {"fields": ["estado_pedido"]}}])
            self.message_user(r, f"Pedido #{pedido.pk} marcado como «{pedido.get_estado_pedido_display()}».",
                              messages.SUCCESS)
            return redirect(volver)

        return require_POST(vista)(request)

    @admin.display(description="unidades", ordering="_unidades")
    def unidades(self, obj):
        return obj._unidades or 0

    @admin.display(description="total", ordering="total")
    def total_clp(self, obj):
        return _pesos(obj.total)

    @admin.display(description="cuenta del cliente")
    def cliente(self, obj):
        if obj.usuario_id is None:
            return "Compra como invitado (sin cuenta)"
        vista = "admin:clientes_usuario_change" if obj.usuario.is_staff else "admin:clientes_cliente_change"
        return format_html('<a href="{}">{}</a>', reverse(vista, args=[obj.usuario_id]), obj.usuario)

    @admin.display(description="dirección de entrega")
    def direccion_entrega(self, obj):
        if obj.metodo_envio == Pedido.MetodoEnvio.RETIRO:
            return "Retiro en tienda (no aplica)"
        return obj.direccion_envio or "Sin dirección registrada"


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
    """Registro contable: se pueden añadir gastos o ingresos, pero no modificar ni borrar
    lo registrado (B3). Una corrección se hace con un movimiento nuevo de signo contrario."""

    list_display = ("fecha", "tipo", "categoria", "monto", "pedido")
    list_filter = ("tipo", "fecha")
    search_fields = ("categoria", "descripcion")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
