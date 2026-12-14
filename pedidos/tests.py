import io
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from catalogo.models import Categoria, Producto
from clientes.models import AYUDANTE

from .models import Carrito, DetalleCarrito, DetallePedido, Pedido

Usuario = get_user_model()
CLAVE = "ClaveSegura.2026"


class CarritoTests(TestCase):
    def setUp(self):
        cat = Categoria.objects.create(nombre="Cepillos")
        datos = {"categoria": cat, "precio_costo": 1000}
        self.cepillo = Producto.objects.create(nombre="Cepillo de pelo", precio_venta=4990, stock=5, **datos)
        # Mismo nombre, distinto producto: no debe agruparse con el anterior.
        self.cepillo2 = Producto.objects.create(nombre="Cepillo de pelo", precio_venta=6990, stock=5, **datos)
        self.peine = Producto.objects.create(nombre="Peine", precio_venta=1500, stock=2, **datos)

    def agregar(self, producto, cantidad=1):
        return self.client.post(
            reverse("pedidos:carrito_agregar"),
            json.dumps({"producto_id": producto.pk, "cantidad": cantidad}),
            content_type="application/json",
        )

    def fijar(self, producto, cantidad):
        return self.client.post(
            reverse("pedidos:carrito_actualizar"),
            json.dumps({"producto_id": producto.pk, "cantidad": cantidad}),
            content_type="application/json",
        )

    def ver(self):
        return self.client.get(reverse("pedidos:carrito")).json()

    def test_agrupa_el_mismo_producto_en_una_linea(self):
        for _ in range(3):
            self.agregar(self.cepillo)
        datos = self.ver()
        self.assertEqual(len(datos["items"]), 1)
        self.assertEqual(datos["items"][0]["cantidad"], 3)
        self.assertEqual(datos["items"][0]["subtotal"], 3 * 4990)
        self.assertEqual(DetalleCarrito.objects.count(), 1)

    def test_productos_distintos_con_mismo_nombre_no_se_agrupan(self):
        self.agregar(self.cepillo)
        self.agregar(self.cepillo2)
        datos = self.ver()
        self.assertEqual(len(datos["items"]), 2)
        self.assertEqual(datos["total"], 4990 + 6990)

    def test_aumentar_disminuir_y_totales(self):
        self.agregar(self.cepillo)
        self.agregar(self.peine)
        datos = self.fijar(self.cepillo, 3).json()
        self.assertEqual(datos["total"], 3 * 4990 + 1500)
        self.assertEqual(datos["unidades"], 4)
        datos = self.fijar(self.cepillo, 2).json()
        self.assertEqual(datos["items"][0]["subtotal"], 2 * 4990)
        self.assertEqual(datos["total"], 2 * 4990 + 1500)

    def test_cantidad_cero_elimina_el_producto(self):
        self.agregar(self.cepillo)
        datos = self.fijar(self.cepillo, 0).json()
        self.assertEqual(datos["items"], [])
        self.assertEqual(datos["total"], 0)

    def test_persiste_entre_recargas(self):
        self.agregar(self.cepillo, 2)
        # Cada GET es como recargar la página con la misma cookie de sesión.
        self.assertEqual(self.ver()["items"][0]["cantidad"], 2)
        self.client.get("/")
        self.assertEqual(self.ver()["items"][0]["cantidad"], 2)

    def test_no_supera_el_stock(self):
        r = self.agregar(self.peine, 3)
        self.assertEqual(r.status_code, 409)
        self.agregar(self.peine, 2)
        self.assertEqual(self.agregar(self.peine).status_code, 409)
        self.assertEqual(self.ver()["items"][0]["cantidad"], 2)

    def test_datos_invalidos(self):
        url = reverse("pedidos:carrito_actualizar")
        for cuerpo in ["no-json", json.dumps({"producto_id": "x"}), json.dumps({"producto_id": self.cepillo.pk, "cantidad": -1})]:
            self.assertEqual(self.client.post(url, cuerpo, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, json.dumps({"producto_id": 9999}), content_type="application/json").status_code, 404)

    def test_producto_desactivado_sale_del_carrito(self):
        self.agregar(self.cepillo)
        self.cepillo.activo = False
        self.cepillo.save()
        self.assertEqual(self.ver()["items"], [])

    def test_carrito_de_invitado_se_fusiona_al_iniciar_sesion(self):
        usuario = Usuario.objects.create_user(email="ana@am.cl", password=CLAVE, nombre="Ana")
        carrito = Carrito.objects.create(usuario=usuario)
        DetalleCarrito.objects.create(carrito=carrito, producto=self.cepillo, cantidad=1)

        self.agregar(self.cepillo, 2)
        self.agregar(self.peine)
        self.client.post(reverse("clientes:acceder"), json.dumps({"email": "ana@am.cl", "password": CLAVE}),
                         content_type="application/json")
        datos = self.ver()
        cantidades = {i["producto_id"]: i["cantidad"] for i in datos["items"]}
        self.assertEqual(cantidades, {self.cepillo.pk: 3, self.peine.pk: 1})
        self.assertEqual(Carrito.objects.count(), 1)

        # Tras salir y volver a entrar, el carrito del usuario sigue ahí.
        self.client.post(reverse("clientes:salir"))
        self.assertEqual(self.ver()["items"], [])
        self.client.force_login(usuario)
        self.assertEqual(len(self.ver()["items"]), 2)


class PedidosAdminTests(TestCase):
    def setUp(self):
        cat = Categoria.objects.create(nombre="Cepillos")
        self.producto = Producto.objects.create(
            categoria=cat, nombre="Cepillo de pelo", precio_costo=1000, precio_venta=4990,
            stock=5, codigo_barras="7801234567890",
        )
        self.despacho = Pedido.objects.create(
            nombre_comprador="Ana", email_comprador="ana@am.cl", metodo_envio="despacho",
            direccion_envio="Av. Siempre Viva 742, Ñuñoa", total=9980, estado_pedido="preparando",
        )
        DetallePedido.objects.create(pedido=self.despacho, producto=self.producto, cantidad=2, precio_unitario=4990)
        self.retiro = Pedido.objects.create(
            nombre_comprador="Bea", email_comprador="bea@am.cl", metodo_envio="retiro", total=4990,
        )
        DetallePedido.objects.create(pedido=self.retiro, producto=self.producto, cantidad=1, precio_unitario=4990)
        self.admin = Usuario.objects.create_superuser(email="admin@am.cl", password=CLAVE, nombre="Admin")
        self.client.force_login(self.admin)

    def test_listado_muestra_estado_productos_y_entrega(self):
        r = self.client.get(reverse("admin:pedidos_pedido_changelist"))
        self.assertContains(r, "Preparando")
        self.assertContains(r, "Ver productos")
        self.assertContains(r, "0/1 listos")
        self.assertNotContains(r, "2 × Cepillo de pelo")  # los productos van en la ventana
        self.assertContains(r, "Despacho a domicilio")
        self.assertContains(r, "Retiro en tienda")

    def test_filtrar_por_estado(self):
        r = self.client.get(reverse("admin:pedidos_pedido_changelist"), {"estado_pedido__exact": "pendiente"})
        self.assertContains(r, "Bea")
        self.assertNotContains(r, "Ana")

    def test_detalle_del_pedido(self):
        r = self.client.get(reverse("admin:pedidos_pedido_change", args=[self.despacho.pk]))
        self.assertEqual(r.status_code, 200)
        for texto in ["Av. Siempre Viva 742, Ñuñoa", "Despacho a domicilio", "Ver productos",
                      reverse("admin:pedidos_pedido_productos", args=[self.despacho.pk])]:
            self.assertContains(r, texto)
        r = self.client.get(reverse("admin:pedidos_pedido_change", args=[self.retiro.pk]))
        self.assertContains(r, "Retiro en tienda (no aplica)")

    def test_ventana_productos_trae_nombre_codigo_y_cantidad(self):
        r = self.client.get(reverse("admin:pedidos_pedido_productos", args=[self.despacho.pk]))
        item = r.json()["items"][0]
        self.assertEqual(
            (item["nombre"], item["codigo_barras"], item["cantidad"], item["listo"]),
            ("Cepillo de pelo", "7801234567890", 2, False),
        )

    def marcar(self, pedido, listo):
        detalle = pedido.detalles.first()
        return self.client.post(
            reverse("admin:pedidos_pedido_marcar_listo", args=[pedido.pk, detalle.pk]),
            json.dumps({"listo": listo}), content_type="application/json",
        )

    def test_listo_cambia_estado_y_se_puede_deshacer(self):
        pagado = Pedido.objects.create(
            nombre_comprador="Caro", email_comprador="c@am.cl", metodo_envio="retiro", total=9980,
            estado_pedido="pagado", estado_pago="aprobado",
        )
        DetallePedido.objects.create(pedido=pagado, producto=self.producto, cantidad=1, precio_unitario=4990)
        DetallePedido.objects.create(pedido=pagado, producto=self.producto, cantidad=1, precio_unitario=4990)
        detalles = list(pagado.detalles.order_by("pk"))
        url = lambda d: reverse("admin:pedidos_pedido_marcar_listo", args=[pagado.pk, d.pk])
        post = lambda d, v: self.client.post(url(d), json.dumps({"listo": v}), content_type="application/json")

        self.assertEqual(post(detalles[0], True).json()["estado_pedido"], "preparando")
        self.assertEqual(post(detalles[1], True).json()["estado_pedido"], "listo")
        self.assertEqual(post(detalles[1], False).json()["estado_pedido"], "preparando")  # deshacer
        self.assertEqual(post(detalles[0], False).json()["estado_pedido"], "pagado")
        self.assertEqual(post(detalles[0], "si").status_code, 400)
        self.assertEqual(self.client.get(url(detalles[0])).status_code, 405)

    def test_no_toca_el_estado_de_pedidos_sin_pagar_o_enviados(self):
        self.assertEqual(self.marcar(self.retiro, True).json()["estado_pedido"], "pendiente")
        self.retiro.refresh_from_db()
        self.assertTrue(self.retiro.detalles.first().preparado)
        enviado = Pedido.objects.create(
            nombre_comprador="Dani", email_comprador="d@am.cl", metodo_envio="retiro",
            estado_pedido="enviado", estado_pago="aprobado",
        )
        DetallePedido.objects.create(pedido=enviado, producto=self.producto, cantidad=1, precio_unitario=4990)
        self.assertEqual(self.marcar(enviado, True).json()["estado_pedido"], "enviado")

    def test_pendientes_son_los_pagados_con_productos_por_guardar(self):
        falta = Pedido.objects.create(
            nombre_comprador="Falta", email_comprador="f@am.cl", metodo_envio="retiro",
            estado_pedido="pagado", estado_pago="aprobado",
        )
        DetallePedido.objects.create(pedido=falta, producto=self.producto, cantidad=1, precio_unitario=4990)
        DetallePedido.objects.create(pedido=falta, producto=self.producto, cantidad=1, precio_unitario=4990, preparado=True)
        completo = Pedido.objects.create(
            nombre_comprador="Completo", email_comprador="k@am.cl", metodo_envio="retiro",
            estado_pedido="listo", estado_pago="aprobado",
        )
        DetallePedido.objects.create(pedido=completo, producto=self.producto, cantidad=1, precio_unitario=4990, preparado=True)

        r = self.client.get(reverse("admin:pedidos_pedido_changelist"), {"por_guardar": "si"})
        nombres = {p.nombre_comprador for p in r.context["cl"].result_list}
        # "Bea" no pagó y "Ana" no tiene el pago aprobado: no se preparan.
        self.assertEqual(nombres, {"Falta"})

    def test_no_se_crean_pedidos_desde_el_panel(self):
        self.assertEqual(self.client.get(reverse("admin:pedidos_pedido_add")).status_code, 403)

    def envejecer(self, *pedidos, minutos=31):
        from datetime import timedelta
        from django.utils import timezone
        Pedido.objects.filter(pk__in=[p.pk for p in pedidos]).update(
            fecha_pedido=timezone.now() - timedelta(minutes=minutos)
        )

    def test_eliminar_desde_la_ficha_solo_sin_pago_y_con_30_minutos(self):
        url = reverse("admin:pedidos_pedido_delete", args=[self.retiro.pk])
        self.assertEqual(self.client.get(url).status_code, 403)  # recién creado: podría estar pagando
        self.envejecer(self.retiro)
        self.assertContains(self.client.get(reverse("admin:pedidos_pedido_change", args=[self.retiro.pk])), url)
        self.client.post(url, {"post": "yes"})
        self.assertFalse(Pedido.objects.filter(pk=self.retiro.pk).exists())

        pagado = Pedido.objects.create(nombre_comprador="P", email_comprador="p@am.cl", metodo_envio="retiro",
                                       estado_pago="aprobado", estado_pedido="pagado")
        self.envejecer(pagado, minutos=600)
        self.assertEqual(self.client.get(reverse("admin:pedidos_pedido_delete", args=[pagado.pk])).status_code, 403)

    def test_accion_eliminar_sin_pago(self):
        rechazado = Pedido.objects.create(nombre_comprador="R", email_comprador="r@am.cl", metodo_envio="retiro",
                                          estado_pago="rechazado", estado_pedido="cancelado")
        pagado = Pedido.objects.create(nombre_comprador="P", email_comprador="p@am.cl", metodo_envio="retiro",
                                       estado_pago="aprobado", estado_pedido="pagado")
        nuevo = Pedido.objects.create(nombre_comprador="N", email_comprador="n@am.cl", metodo_envio="retiro")
        self.envejecer(self.retiro, rechazado, pagado)
        url = reverse("admin:pedidos_pedido_changelist")
        ids = [str(p.pk) for p in (self.retiro, rechazado, pagado, nuevo)]
        datos = {"action": "eliminar_sin_pago", "_selected_action": ids}

        r = self.client.post(url, datos)  # primero confirma
        self.assertContains(r, "¿Eliminar estos pedidos?")
        self.assertEqual(len(r.context["pedidos"]), 2)
        self.assertTrue(Pedido.objects.filter(pk=self.retiro.pk).exists())

        r = self.client.post(url, {**datos, "confirmado": "si"}, follow=True)
        self.assertContains(r, "Se eliminaron 2 pedido(s)")
        self.assertContains(r, "2 pedido(s) no se eliminaron")
        quedan = set(Pedido.objects.values_list("pk", flat=True))
        self.assertEqual(quedan, {self.despacho.pk, pagado.pk, nuevo.pk})

    def test_sin_accion_masiva_de_django(self):
        r = self.client.get(reverse("admin:pedidos_pedido_changelist"))
        self.assertNotContains(r, 'value="delete_selected"')
        self.assertContains(r, 'value="eliminar_sin_pago"')

    def test_ayudante_no_ve_pedidos(self):
        call_command("crear_roles", stdout=io.StringIO())
        ayudante = Usuario.objects.create_user(email="ayu@am.cl", password=CLAVE, nombre="Ayu", is_staff=True)
        ayudante.groups.add(Group.objects.get(name=AYUDANTE))
        self.client.force_login(ayudante)
        self.assertEqual(self.client.get(reverse("admin:pedidos_pedido_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:catalogo_producto_changelist")).status_code, 200)
        # Puede gestionar la galería de fotos dentro del producto.
        self.assertTrue(ayudante.has_perm("catalogo.delete_fotoproducto"))


# ---------------------------------------------------------------------------
# Checkout + Webpay Plus (Transbank simulado: los tests no salen a internet)
# ---------------------------------------------------------------------------
from unittest import mock

from django.core.cache import cache
from django.test import override_settings

from catalogo.models import HistorialInventario
from transbank.error.transaction_commit_error import TransactionCommitError
from transbank.error.transaction_create_error import TransactionCreateError

from .models import MovimientoFinanciero


def respuesta_commit(pedido, **cambios):
    datos = {
        "vci": "TSY", "amount": int(pedido.total), "status": "AUTHORIZED",
        "buy_order": f"AM{pedido.pk}", "session_id": pedido.sesion_pago,
        "card_detail": {"card_number": "6623"}, "accounting_date": "1118",
        "transaction_date": "2026-11-18T15:00:00.000Z", "authorization_code": "1213",
        "payment_type_code": "VN", "response_code": 0, "installments_number": 0,
    }
    datos.update(cambios)
    return datos


@override_settings(COSTO_DESPACHO=3990)
class WebpayTests(TestCase):
    DATOS = {"nombre": "Ana Pérez", "email": "ana@am.cl", "telefono": "+56911112222", "metodo_envio": "retiro"}

    def setUp(self):
        cache.clear()  # el límite de checkouts por IP (N3) vive en la caché
        cat = Categoria.objects.create(nombre="Labiales")
        self.labial = Producto.objects.create(
            nombre="Labial rojo", precio_venta=4990, precio_costo=2000, stock=5, categoria=cat
        )
        self.client.post(
            reverse("pedidos:carrito_agregar"),
            json.dumps({"producto_id": self.labial.pk, "cantidad": 2}),
            content_type="application/json",
        )

    def pagar(self, **datos):
        crear = {"token": "tok123", "url": "https://webpay3gint.transbank.cl/webpayserver/initTransaction"}
        with mock.patch("pedidos.webpay.Transaction.create", return_value=crear) as m:
            r = self.client.post(reverse("pedidos:checkout"), {**self.DATOS, **datos})
        return r, m

    def test_checkout_vacio_vuelve_al_carrito(self):
        self.client.cookies.clear()
        r = self.client.get(reverse("pedidos:checkout"))
        self.assertRedirects(r, reverse("catalogo:inicio") + "?carrito=1", fetch_redirect_response=False)

    def test_crea_pedido_y_redirige_a_webpay(self):
        r, m = self.pagar()
        pedido = Pedido.objects.get()
        self.assertContains(r, 'name="token_ws" value="tok123"')
        self.assertContains(r, "webpay3gint.transbank.cl")
        self.assertEqual(pedido.total, 9980)
        self.assertEqual(pedido.transaccion_id, "tok123")
        orden, _sesion, monto, retorno = m.call_args.args
        self.assertEqual((orden, monto), (f"AM{pedido.pk}", 9980))
        self.assertTrue(retorno.endswith(reverse("pedidos:webpay_retorno")))
        self.labial.refresh_from_db()
        self.assertEqual(self.labial.stock, 3)  # reservado mientras se paga (M2)

    def test_despacho_suma_envio_y_exige_direccion(self):
        r, _ = self.pagar(metodo_envio="despacho")
        self.assertContains(r, "Indica la dirección")
        self.assertFalse(Pedido.objects.exists())
        self.pagar(metodo_envio="despacho", direccion="Av. Siempre Viva 742")
        self.assertEqual(Pedido.objects.get().total, 9980 + 3990)

    def test_error_al_crear_transaccion(self):
        with mock.patch("pedidos.webpay.Transaction.create", side_effect=TransactionCreateError("caído")):
            r = self.client.post(reverse("pedidos:checkout"), self.DATOS)
        self.assertContains(r, "No pudimos conectar con Webpay")
        self.assertEqual(Pedido.objects.get().estado_pedido, Pedido.Estado.CANCELADO)

    def retorno(self, metodo="get", **datos):
        return getattr(self.client, metodo)(reverse("pedidos:webpay_retorno"), datos)

    def test_pago_aprobado(self):
        self.pagar()
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido)):
            r = self.retorno(token_ws="tok123")
        self.assertRedirects(r, reverse("pedidos:resultado", args=[pedido.pk]), fetch_redirect_response=False)
        pedido.refresh_from_db()
        self.assertEqual((pedido.estado_pago, pedido.estado_pedido), ("aprobado", "pagado"))
        self.assertEqual((pedido.codigo_autorizacion, pedido.tarjeta_final), ("1213", "6623"))
        self.labial.refresh_from_db()
        self.assertEqual(self.labial.stock, 3)
        self.assertTrue(HistorialInventario.objects.filter(producto=self.labial, cantidad=2).exists())
        self.assertEqual(MovimientoFinanciero.objects.get().monto, 9980)

        r = self.client.get(reverse("pedidos:resultado", args=[pedido.pk]))
        self.assertContains(r, "Gracias por tu compra")
        self.assertContains(r, "1213")
        self.assertEqual(self.client.get(reverse("pedidos:carrito")).json()["unidades"], 0)

    def test_retorno_repetido_no_confirma_dos_veces(self):
        self.pagar()
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido)) as m:
            self.retorno(token_ws="tok123")
            self.retorno("post", token_ws="tok123")
        self.assertEqual(m.call_count, 1)
        self.labial.refresh_from_db()
        self.assertEqual(self.labial.stock, 3)

    def test_pago_rechazado(self):
        self.pagar()
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit",
                        return_value=respuesta_commit(pedido, response_code=-1, status="FAILED")):
            self.retorno(token_ws="tok123")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado_pago, "rechazado")
        self.labial.refresh_from_db()
        self.assertEqual(self.labial.stock, 5)
        r = self.client.get(reverse("pedidos:resultado", args=[pedido.pk]))
        self.assertContains(r, "rechazado")
        self.assertEqual(self.client.get(reverse("pedidos:carrito")).json()["unidades"], 2)

    def test_monto_distinto_no_se_aprueba(self):
        self.pagar()
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido, amount=1)):
            self.retorno(token_ws="tok123")
        self.assertEqual(Pedido.objects.get().estado_pago, "rechazado")

    def test_commit_con_error(self):
        self.pagar()
        with mock.patch("pedidos.webpay.Transaction.commit", side_effect=TransactionCommitError("x")):
            self.retorno(token_ws="tok123")
        self.assertEqual(Pedido.objects.get().estado_pago, "rechazado")

    def test_anulado_por_la_clienta(self):
        self.pagar()
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit") as m:
            self.retorno("post", TBK_TOKEN="tok123", TBK_ORDEN_COMPRA=f"AM{pedido.pk}", TBK_ID_SESION="s")
        m.assert_not_called()
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado_pedido, "cancelado")
        r = self.client.get(reverse("pedidos:resultado", args=[pedido.pk]))
        self.assertContains(r, "anulado")

    def test_timeout_solo_cancela_pedidos_de_la_sesion(self):
        self.pagar()
        pedido = Pedido.objects.get()
        otro = self.client_class()
        r = otro.post(reverse("pedidos:webpay_retorno"), {"TBK_ORDEN_COMPRA": f"AM{pedido.pk}", "TBK_ID_SESION": "s"})
        self.assertEqual(r.status_code, 404)
        self.retorno("post", TBK_ORDEN_COMPRA=f"AM{pedido.pk}", TBK_ID_SESION="s")
        self.assertEqual(Pedido.objects.get().estado_pedido, "cancelado")

    def test_token_desconocido(self):
        self.assertEqual(self.retorno(token_ws="no-existe").status_code, 404)

    def test_comprobante_ajeno_no_se_ve(self):
        self.pagar()
        pedido = Pedido.objects.get()
        otro = self.client_class()
        self.assertEqual(otro.get(reverse("pedidos:resultado", args=[pedido.pk])).status_code, 404)


class OpcionesDeCompraTests(TestCase):
    def test_invitado_ve_opciones_al_pagar_y_no_en_el_encabezado(self):
        r = self.client.get(reverse("catalogo:inicio"))
        self.assertContains(r, 'id="opcionesCompra"')
        self.assertContains(r, 'id="pagarConCuenta"')
        self.assertContains(r, 'id="registroDesdePago"')
        self.assertNotContains(r, 'id="invitado"')
        self.assertContains(r, 'data-abrir="modalAcceder"')  # Acceder sigue arriba

    def test_con_sesion_no_hay_opciones(self):
        u = Usuario.objects.create_user(email="c@am.cl", password=CLAVE, nombre="C")
        self.client.force_login(u)
        r = self.client.get(reverse("catalogo:inicio"))
        self.assertNotContains(r, 'id="opcionesCompra"')
        self.assertContains(r, 'id="pagar"')


# ---------------------------------------------------------------------------
# Remediación M1: Transbank nunca recibe la clave de sesión de Django
# ---------------------------------------------------------------------------
@override_settings(COSTO_DESPACHO=3990)
class CompraBase(TestCase):
    DATOS = WebpayTests.DATOS

    def setUp(self):
        cache.clear()  # el límite de checkouts por IP (N3) vive en la caché
        cat = Categoria.objects.create(nombre="Labiales")
        self.labial = Producto.objects.create(
            nombre="Labial rojo", precio_venta=4990, precio_costo=2000, stock=5, categoria=cat
        )

    def agregar(self, cliente, cantidad=1, producto=None):
        cliente.post(
            reverse("pedidos:carrito_agregar"),
            json.dumps({"producto_id": (producto or self.labial).pk, "cantidad": cantidad}),
            content_type="application/json",
        )

    def pagar(self, cliente, token="tok123"):
        crear = {"token": token, "url": "https://webpay3gint.transbank.cl/webpayserver/initTransaction"}
        with mock.patch("pedidos.webpay.Transaction.create", return_value=crear) as m:
            r = cliente.post(reverse("pedidos:checkout"), self.DATOS)
        return r, m


class M1SesionPagoTests(CompraBase):
    def test_session_id_enviado_no_es_la_sesion_de_django(self):
        self.agregar(self.client)
        _, m = self.pagar(self.client)
        pedido = Pedido.objects.get()
        clave_sesion = self.client.session.session_key
        cookie = self.client.cookies["sessionid"].value
        self.assertTrue(clave_sesion)
        _orden, session_id, _monto, _retorno = m.call_args.args
        self.assertEqual(session_id, pedido.sesion_pago)
        self.assertGreaterEqual(len(session_id), 40)
        self.assertLessEqual(len(session_id), 61)  # límite de Transbank
        for valor in m.call_args.args:
            self.assertNotIn(clave_sesion, str(valor))
            self.assertNotIn(cookie, str(valor))

    def test_usuario_con_sesion_tampoco_comparte_su_sesion(self):
        u = Usuario.objects.create_user(email="c@am.cl", password=CLAVE, nombre="C")
        self.client.force_login(u)
        self.agregar(self.client)
        _, m = self.pagar(self.client)
        self.assertNotIn(self.client.session.session_key, [str(a) for a in m.call_args.args])
        self.assertEqual(Pedido.objects.get().usuario, u)  # se conserva la asociación

    def test_sesion_pago_distinta_en_cada_pedido(self):
        self.agregar(self.client)
        self.pagar(self.client, token="t1")
        self.agregar(self.client)
        self.pagar(self.client, token="t2")
        a, b = Pedido.objects.order_by("pk").values_list("sesion_pago", flat=True)
        self.assertNotEqual(a, b)

    def test_commit_con_session_id_distinto_no_se_aprueba(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit",
                        return_value=respuesta_commit(pedido, session_id="otra")):
            self.client.get(reverse("pedidos:webpay_retorno"), {"token_ws": "tok123"})
        self.assertEqual(Pedido.objects.get().estado_pago, "rechazado")

    def test_retorno_desde_otro_navegador_no_da_acceso_al_comprobante(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        otro = self.client_class()
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido)):
            r = otro.get(reverse("pedidos:webpay_retorno"), {"token_ws": "tok123"})
        self.assertEqual(otro.get(r.url).status_code, 404)  # ni con el token ve el comprobante
        self.assertNotIn("_auth_user_id", otro.session)
        self.assertEqual(self.client.get(r.url).status_code, 200)

    def test_logs_y_respuestas_sin_la_clave_de_sesion(self):
        self.agregar(self.client)
        with self.assertLogs("pedidos.views", level="ERROR") as logs, mock.patch(
            "pedidos.webpay.Transaction.create", side_effect=TransactionCreateError("caído")
        ):
            r = self.client.post(reverse("pedidos:checkout"), self.DATOS)
        clave = self.client.session.session_key
        self.assertNotIn(clave, "\n".join(logs.output))
        self.assertNotIn(clave, r.content.decode())
        r, _ = self.pagar(self.client)
        self.assertNotIn(clave, r.content.decode())


# ---------------------------------------------------------------------------
# Remediación M2: reserva de stock (sin sobreventa ni stock negativo)
# ---------------------------------------------------------------------------
from datetime import timedelta

from django.utils import timezone

from . import stock


class M2ReservaStockTests(CompraBase):
    def setUp(self):
        super().setUp()
        self.labial.stock = 1
        self.labial.save()

    def stock_actual(self):
        self.labial.refresh_from_db()
        return self.labial.stock

    def retorno(self, cliente, **datos):
        return cliente.post(reverse("pedidos:webpay_retorno"), datos)

    def test_dos_compradores_por_la_ultima_unidad(self):
        otro = self.client_class()
        self.agregar(self.client)
        self.agregar(otro)  # ambos la tienen en el carrito
        self.pagar(self.client)
        r, m = self.pagar(otro, token="tok999")
        # Su carrito se ajusta al stock disponible (ya reservado) y queda vacío.
        self.assertRedirects(r, reverse("catalogo:inicio") + "?carrito=1", fetch_redirect_response=False)
        m.assert_not_called()  # el segundo ni siquiera llega a Webpay
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(self.stock_actual(), 0)

    def test_carrera_entre_revisar_el_carrito_y_reservar(self):
        # Otra compra se lleva la unidad justo después de revisar el carrito: la
        # reserva (UPDATE condicional) es la que lo detecta.
        self.agregar(self.client)
        def otra_compra():
            Producto.objects.filter(pk=self.labial.pk).update(stock=0)
            return 0
        with mock.patch("pedidos.views.stock.liberar_vencidas", side_effect=otra_compra):
            r, m = self.pagar(self.client)
        self.assertContains(r, "Ya no queda stock suficiente de Labial rojo")
        m.assert_not_called()
        self.assertFalse(Pedido.objects.exists())
        self.assertEqual(self.stock_actual(), 0)

    def test_rechazo_devuelve_la_unidad_y_otro_puede_comprarla(self):
        otro = self.client_class()
        self.agregar(self.client)
        self.agregar(otro)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit",
                        return_value=respuesta_commit(pedido, response_code=-1, status="FAILED")):
            self.retorno(self.client, token_ws="tok123")
        self.assertEqual(self.stock_actual(), 1)
        self.pagar(otro, token="tok999")
        self.assertEqual(self.stock_actual(), 0)
        self.assertEqual(Pedido.objects.filter(estado_pedido="pendiente").count(), 1)

    def test_anulacion_timeout_y_errores_devuelven_el_stock(self):
        casos = [
            lambda p: self.retorno(self.client, TBK_TOKEN="tok123", TBK_ORDEN_COMPRA=f"AM{p.pk}"),
            lambda p: self.retorno(self.client, TBK_ORDEN_COMPRA=f"AM{p.pk}"),
            lambda p: self.retorno(self.client, token_ws="tok123", TBK_TOKEN="tok123"),
        ]
        for caso in casos:
            with self.subTest(caso=casos.index(caso)):
                self.agregar(self.client)
                self.pagar(self.client)
                pedido = Pedido.objects.get(estado_pedido="pendiente")
                self.assertEqual(self.stock_actual(), 0)
                caso(pedido)
                self.assertEqual(self.stock_actual(), 1)
                self.assertFalse(Pedido.objects.get(pk=pedido.pk).stock_descontado)

    def test_commit_fallido_y_create_fallido_devuelven_el_stock(self):
        self.agregar(self.client)
        self.pagar(self.client)
        with mock.patch("pedidos.webpay.Transaction.commit", side_effect=TransactionCommitError("x")):
            self.retorno(self.client, token_ws="tok123")
        self.assertEqual(self.stock_actual(), 1)
        self.agregar(self.client)
        with mock.patch("pedidos.webpay.Transaction.create", side_effect=TransactionCreateError("x")):
            self.client.post(reverse("pedidos:checkout"), self.DATOS)
        self.assertEqual(self.stock_actual(), 1)

    def test_aprobado_y_retornos_repetidos_no_descuentan_dos_veces(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido)):
            for _ in range(3):
                self.retorno(self.client, token_ws="tok123")
            self.retorno(self.client, TBK_TOKEN="tok123", TBK_ORDEN_COMPRA=f"AM{pedido.pk}")
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado_pago, "aprobado")
        self.assertEqual(self.stock_actual(), 0)
        self.assertEqual(HistorialInventario.objects.filter(producto=self.labial).count(), 1)

    def test_reserva_vencida_se_libera_y_no_se_confirma_despues(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        Pedido.objects.filter(pk=pedido.pk).update(fecha_pedido=timezone.now() - timedelta(minutes=31))
        salida = io.StringIO()
        call_command("liberar_reservas", stdout=salida)
        self.assertIn("1 pedido(s)", salida.getvalue())
        self.assertEqual(self.stock_actual(), 1)
        self.assertEqual(Pedido.objects.get().estado_pedido, "cancelado")
        with mock.patch("pedidos.webpay.Transaction.commit") as m:
            self.retorno(self.client, token_ws="tok123")
        m.assert_not_called()  # sin commit Transbank no cobra
        self.assertEqual(self.stock_actual(), 1)
        self.assertEqual(stock.liberar_vencidas(), 0)  # idempotente

    def test_reserva_reciente_no_se_libera(self):
        self.agregar(self.client)
        self.pagar(self.client)
        self.assertEqual(stock.liberar_vencidas(), 0)
        self.assertEqual(self.stock_actual(), 0)

    def test_carrito_recupera_unidades_de_reservas_vencidas(self):
        otro = self.client_class()
        self.agregar(self.client)
        self.pagar(self.client)
        r = otro.post(reverse("pedidos:carrito_agregar"),
                      json.dumps({"producto_id": self.labial.pk, "cantidad": 1}), content_type="application/json")
        self.assertEqual(r.status_code, 409)
        Pedido.objects.update(fecha_pedido=timezone.now() - timedelta(minutes=31))
        r = otro.post(reverse("pedidos:carrito_agregar"),
                      json.dumps({"producto_id": self.labial.pk, "cantidad": 1}), content_type="application/json")
        self.assertEqual(r.status_code, 200)

    def test_eliminar_pedido_sin_pago_devuelve_stock(self):
        self.agregar(self.client)
        self.pagar(self.client)
        Pedido.objects.all().delete()  # mismo camino que la acción del panel
        self.assertEqual(self.stock_actual(), 1)

    def test_eliminar_pedido_ya_cancelado_no_devuelve_dos_veces(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        self.retorno(self.client, TBK_TOKEN="tok123", TBK_ORDEN_COMPRA=f"AM{pedido.pk}")
        Pedido.objects.get().delete()
        self.assertEqual(self.stock_actual(), 1)

    def test_descontar_es_todo_o_nada_y_nunca_negativo(self):
        otro = Producto.objects.create(nombre="Base", precio_venta=1, precio_costo=1, stock=5,
                                       categoria=self.labial.categoria)
        with self.assertRaises(stock.StockInsuficiente):
            stock.descontar([(otro.pk, 2, "Base"), (self.labial.pk, 2, "Labial rojo")])
        otro.refresh_from_db()
        self.assertEqual((otro.stock, self.stock_actual()), (5, 1))

    def test_producto_desactivado_no_se_reserva(self):
        self.agregar(self.client)
        Producto.objects.filter(pk=self.labial.pk).update(activo=False)
        r, m = self.pagar(self.client)
        m.assert_not_called()
        self.assertFalse(Pedido.objects.exists())

    # Pedidos creados antes de la reserva (stock_descontado=False)
    def pedido_antiguo(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        stock.liberar(pedido)  # simula un pedido anterior a la migración
        Pedido.objects.filter(pk=pedido.pk).update(sesion_pago="")
        pedido.refresh_from_db()
        return pedido

    def test_pedido_antiguo_descuenta_al_aprobar(self):
        pedido = self.pedido_antiguo()
        self.assertEqual(self.stock_actual(), 1)
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(pedido, session_id="x")):
            self.retorno(self.client, token_ws="tok123")
        self.assertEqual(Pedido.objects.get().estado_pago, "aprobado")
        self.assertEqual(self.stock_actual(), 0)

    def test_pedido_antiguo_sin_stock_no_se_confirma(self):
        pedido = self.pedido_antiguo()
        Producto.objects.filter(pk=self.labial.pk).update(stock=0)
        with mock.patch("pedidos.webpay.Transaction.commit") as m:
            self.retorno(self.client, token_ws="tok123")
        m.assert_not_called()
        pedido.refresh_from_db()
        self.assertEqual((pedido.estado_pago, pedido.estado_pedido), ("rechazado", "cancelado"))
        self.assertEqual(self.stock_actual(), 0)


# ---------------------------------------------------------------------------
# M2 con concurrencia real: solo en PostgreSQL (SQLite en memoria no admite
# varias conexiones escribiendo a la vez en los tests).
# ---------------------------------------------------------------------------
import threading
import unittest

from django.db import connection
from django.test import Client, TransactionTestCase


@unittest.skipUnless(connection.vendor == "postgresql", "requiere PostgreSQL")
@override_settings(COSTO_DESPACHO=3990)
class M2ConcurrenciaPostgresTests(TransactionTestCase):
    COMPRADORES = 8

    def setUp(self):
        cache.clear()  # el límite de checkouts por IP (N3) vive en la caché

    def test_compras_simultaneas_de_la_ultima_unidad(self):
        cat = Categoria.objects.create(nombre="Perfumes")
        perfume = Producto.objects.create(nombre="Perfume", precio_venta=1000, precio_costo=500,
                                          stock=1, categoria=cat)
        clientes = [Client() for _ in range(self.COMPRADORES)]
        for c in clientes:
            c.post(reverse("pedidos:carrito_agregar"),
                   json.dumps({"producto_id": perfume.pk, "cantidad": 1}), content_type="application/json")
        barrera = threading.Barrier(self.COMPRADORES)
        errores = []

        def comprar(c):
            from django.db import connection as conexion
            try:
                barrera.wait()
                c.post(reverse("pedidos:checkout"), CompraBase.DATOS)
            except Exception as e:  # noqa: BLE001
                errores.append(e)
            finally:
                conexion.close()

        crear = {"token": "tok", "url": "https://webpay3gint.transbank.cl/x"}
        with mock.patch("pedidos.webpay.Transaction.create", return_value=crear):
            hilos = [threading.Thread(target=comprar, args=(c,)) for c in clientes]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()

        self.assertEqual(errores, [])
        perfume.refresh_from_db()
        self.assertEqual(perfume.stock, 0)
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(DetallePedido.objects.aggregate(t=Sum("cantidad"))["t"], 1)

    def test_descuentos_simultaneos_nunca_dejan_stock_negativo(self):
        cat = Categoria.objects.create(nombre="Shampoo")
        shampoo = Producto.objects.create(nombre="Shampoo", precio_venta=1000, precio_costo=500,
                                          stock=5, categoria=cat)
        barrera = threading.Barrier(20)
        exitos = []

        def tomar():
            from django.db import connection as conexion
            try:
                barrera.wait()
                stock.descontar([(shampoo.pk, 1, "Shampoo")])
                exitos.append(1)
            except stock.StockInsuficiente:
                pass
            finally:
                conexion.close()

        hilos = [threading.Thread(target=tomar) for _ in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        shampoo.refresh_from_db()
        self.assertEqual((len(exitos), shampoo.stock), (5, 0))


from django.db.models import Sum  # noqa: E402


# ---------------------------------------------------------------------------
# Remediación B1: comprobantes de invitado tras iniciar sesión
# ---------------------------------------------------------------------------
class B1ComprobanteInvitadoTests(CompraBase):
    def test_quien_inicia_sesion_despues_no_ve_el_comprobante_del_invitado(self):
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        url = reverse("pedidos:resultado", args=[pedido.pk])
        self.assertEqual(self.client.get(url).status_code, 200)  # el invitado sí lo ve
        Usuario.objects.create_user(email="otra@am.cl", password=CLAVE, nombre="Otra")
        r = self.client.post(reverse("clientes:acceder"),
                             json.dumps({"email": "otra@am.cl", "password": CLAVE}), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_la_duena_sigue_viendo_sus_pedidos(self):
        u = Usuario.objects.create_user(email="duena@am.cl", password=CLAVE, nombre="Dueña")
        self.client.force_login(u)
        self.agregar(self.client)
        self.pagar(self.client)
        pedido = Pedido.objects.get()
        self.client.logout()
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("pedidos:resultado", args=[pedido.pk])).status_code, 200)


# ---------------------------------------------------------------------------
# Remediación B3: estados de pedido/pago desde el panel y movimientos inmutables
# ---------------------------------------------------------------------------
class B3PedidosPanelTests(CompraBase):
    def setUp(self):
        super().setUp()
        self.admin = Usuario.objects.create_superuser(email="adm@am.cl", password=CLAVE, nombre="Adm")
        self.agregar(self.client, cantidad=2)
        self.pagar(self.client)
        self.pedido = Pedido.objects.get()
        self.panel = self.client_class()
        self.panel.force_login(self.admin)

    def guardar(self, **estados):
        datos = {"estado_pedido": self.pedido.estado_pedido, "estado_pago": self.pedido.estado_pago, **estados}
        return self.panel.post(reverse("admin:pedidos_pedido_change", args=[self.pedido.pk]), datos)

    def test_no_se_puede_marcar_pagado_un_pedido_sin_cobro(self):
        r = self.guardar(estado_pago="aprobado", estado_pedido="pagado")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "El estado del pago lo registra Webpay")
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado_pago, "pendiente")

    def test_no_se_despacha_un_pedido_sin_pago(self):
        r = self.guardar(estado_pedido="enviado")
        self.assertContains(r, "solo puede quedar pendiente o cancelado")
        self.assertEqual(Pedido.objects.get().estado_pedido, "pendiente")

    def test_cancelar_desde_el_panel_devuelve_la_reserva(self):
        self.assertEqual(Producto.objects.get().stock, 3)
        r = self.guardar(estado_pedido="cancelado")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Producto.objects.get().stock, 5)
        self.guardar(estado_pedido="cancelado")  # guardar de nuevo no devuelve dos veces
        self.assertEqual(Producto.objects.get().stock, 5)

    def test_pago_aprobado_se_puede_marcar_reembolsado(self):
        with mock.patch("pedidos.webpay.Transaction.commit", return_value=respuesta_commit(self.pedido)):
            self.client.get(reverse("pedidos:webpay_retorno"), {"token_ws": "tok123"})
        self.pedido.refresh_from_db()
        r = self.guardar(estado_pago="reembolsado")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Pedido.objects.get().estado_pago, "reembolsado")
        r = self.guardar(estado_pago="aprobado")  # no se vuelve atrás
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado_pago, "reembolsado")

    def test_movimientos_financieros_no_se_modifican_ni_se_borran(self):
        m = MovimientoFinanciero.objects.create(tipo="ingreso", categoria="Venta", monto=100)
        self.panel.post(reverse("admin:pedidos_movimientofinanciero_change", args=[m.pk]),
                        {"tipo": "egreso", "categoria": "x", "monto": "999999"})
        m.refresh_from_db()
        self.assertEqual(m.monto, 100)
        r = self.panel.post(reverse("admin:pedidos_movimientofinanciero_delete", args=[m.pk]), {"post": "yes"})
        self.assertEqual(r.status_code, 403)
        # Añadir un gasto sigue permitido.
        self.panel.post(reverse("admin:pedidos_movimientofinanciero_add"),
                        {"tipo": "egreso", "categoria": "Arriendo", "monto": "1000", "descripcion": ""})
        self.assertTrue(MovimientoFinanciero.objects.filter(categoria="Arriendo").exists())


class EstadoDesdeLaListaTests(TestCase):
    """En la lista, un botón según el método de envío (retiro → Entregado; despacho →
    Enviado → Entregado), con ventana de confirmación y validado en el servidor."""

    def setUp(self):
        self.admin = Usuario.objects.create_superuser(email="lista@am.cl", password=CLAVE, nombre="L")
        self.client.force_login(self.admin)
        self.despacho = Pedido.objects.create(nombre_comprador="Ana", email_comprador="a@am.cl", metodo_envio="despacho",
                                              estado_pago="aprobado", estado_pedido="listo", total=1)
        self.retiro = Pedido.objects.create(nombre_comprador="Cata", email_comprador="c@am.cl", metodo_envio="retiro",
                                            estado_pago="aprobado", estado_pedido="listo", total=1)
        self.sin_pago = Pedido.objects.create(nombre_comprador="Bea", email_comprador="b@am.cl", metodo_envio="retiro",
                                              estado_pago="pendiente", estado_pedido="pendiente", total=1)

    def avanzar(self, pedido, estado):
        return self.client.post(reverse("admin:pedidos_pedido_avanzar", args=[pedido.pk]),
                                {"estado": estado, "volver": reverse("admin:pedidos_pedido_changelist") + "?o=1"})

    def test_la_lista_muestra_botones_y_no_desplegable(self):
        r = self.client.get(reverse("admin:pedidos_pedido_changelist"))
        self.assertNotContains(r, 'name="form-0-estado_pedido"')
        self.assertContains(r, "Marcar entregado")
        self.assertContains(r, "Marcar enviado")
        self.assertContains(r, "¿Seguro que quieres marcar el pedido #%d" % self.retiro.pk)

    def test_retiro_en_tienda_pasa_directo_a_entregado(self):
        r = self.avanzar(self.retiro, "entregado")
        self.assertRedirects(r, reverse("admin:pedidos_pedido_changelist") + "?o=1", fetch_redirect_response=False)
        self.retiro.refresh_from_db()
        self.assertEqual(self.retiro.estado_pedido, "entregado")
        self.assertIsNone(self.retiro.siguiente_estado_entrega)

    def test_despacho_pasa_por_enviado_y_luego_entregado(self):
        self.assertEqual(self.avanzar(self.despacho, "entregado").status_code, 302)
        self.despacho.refresh_from_db()
        self.assertEqual(self.despacho.estado_pedido, "listo")  # no se salta Enviado
        for estado in ("enviado", "entregado"):
            self.avanzar(self.despacho, estado)
            self.despacho.refresh_from_db()
            self.assertEqual(self.despacho.estado_pedido, estado)

    def test_no_avanza_pedidos_sin_pago_ni_por_get(self):
        self.avanzar(self.sin_pago, "entregado")
        self.sin_pago.refresh_from_db()
        self.assertEqual(self.sin_pago.estado_pedido, "pendiente")
        r = self.client.get(reverse("admin:pedidos_pedido_avanzar", args=[self.retiro.pk]))
        self.assertEqual(r.status_code, 405)

    def test_volver_externo_se_ignora(self):
        r = self.client.post(reverse("admin:pedidos_pedido_avanzar", args=[self.retiro.pk]),
                             {"estado": "entregado", "volver": "https://malo.example/"})
        self.assertRedirects(r, reverse("admin:pedidos_pedido_changelist"), fetch_redirect_response=False)



class FiltrosConEmbudoTests(TestCase):
    """Los filtros de las listas del panel se abren con el botón del embudo."""

    def setUp(self):
        self.client.force_login(Usuario.objects.create_superuser(email="filtros@am.cl", password=CLAVE, nombre="F"))

    def test_lista_con_boton_embudo_y_ventana(self):
        url = reverse("admin:pedidos_pedido_changelist")
        r = self.client.get(url)
        self.assertContains(r, 'class="btn-filtros"')
        self.assertContains(r, 'id="ventanaFiltros"')
        self.assertContains(r, "js/admin_filtros.js")
        self.assertContains(r, 'data-params="metodo_envio__exact')  # desplegable por filtro
        html = r.content.decode()
        self.assertLess(html.index('type="submit" value="Buscar"'), html.index('class="btn-filtros'))
        self.assertNotContains(r, "Quitar filtros")

    def test_filtro_activo_marca_el_boton(self):
        r = self.client.get(reverse("admin:pedidos_pedido_changelist") + "?metodo_envio__exact=retiro")
        self.assertContains(r, 'class="btn-filtros activo"')
        self.assertContains(r, "Quitar filtros")


# ---------------------------------------------------------------------------
# Auditoría 2026-12-14, N3: límite de checkouts por IP (reservas sin pagar)
# ---------------------------------------------------------------------------
from . import views as vistas_pedidos  # noqa: E402


class N3LimiteCheckoutTests(CompraBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.labial.stock = 50
        self.labial.save()

    def checkout(self, ip):
        cliente = Client(REMOTE_ADDR=ip)
        self.agregar(cliente)
        crear = {"token": "tok", "url": "https://webpay3gint.transbank.cl/webpayserver/initTransaction"}
        with mock.patch("pedidos.webpay.Transaction.create", return_value=crear):
            return cliente.post(reverse("pedidos:checkout"), self.DATOS)

    def test_bloquea_reservas_masivas_desde_una_ip(self):
        for _ in range(vistas_pedidos.MAX_CHECKOUTS_IP):
            self.assertContains(self.checkout("10.0.0.1"), "token_ws")
        r = self.checkout("10.0.0.1")
        self.assertContains(r, "demasiados pagos seguidos")
        self.assertEqual(Pedido.objects.count(), vistas_pedidos.MAX_CHECKOUTS_IP)
        self.labial.refresh_from_db()
        self.assertEqual(self.labial.stock, 50 - vistas_pedidos.MAX_CHECKOUTS_IP)  # no reservó más

    def test_otra_ip_puede_comprar(self):
        for _ in range(vistas_pedidos.MAX_CHECKOUTS_IP):
            self.checkout("10.0.0.1")
        self.assertContains(self.checkout("10.0.0.2"), "token_ws")

    def test_formulario_invalido_no_cuenta(self):
        cliente = Client(REMOTE_ADDR="10.0.0.3")
        self.agregar(cliente)
        for _ in range(vistas_pedidos.MAX_CHECKOUTS_IP + 2):
            cliente.post(reverse("pedidos:checkout"), {**self.DATOS, "email": "no-es-correo"})
        self.assertContains(self.checkout("10.0.0.3"), "token_ws")
