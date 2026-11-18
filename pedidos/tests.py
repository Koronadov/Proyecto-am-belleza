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

from django.test import override_settings

from catalogo.models import HistorialInventario
from transbank.error.transaction_commit_error import TransactionCommitError
from transbank.error.transaction_create_error import TransactionCreateError

from .models import MovimientoFinanciero


def respuesta_commit(pedido, **cambios):
    datos = {
        "vci": "TSY", "amount": int(pedido.total), "status": "AUTHORIZED",
        "buy_order": f"AM{pedido.pk}", "session_id": "s",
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
        self.assertEqual(self.labial.stock, 5)  # aún no se descuenta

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
