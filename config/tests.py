"""Tests de configuración: Webpay (M3), cabeceras HTTPS/HSTS (B4) y CSP."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from catalogo.models import Categoria, Producto

from .middleware import POLITICA
from .validacion_webpay import validar_webpay

RAIZ = Path(settings.BASE_DIR)


# ---------------------------------------------------------------------------
# M3: Webpay no usa en silencio el ambiente de pruebas en producción
# ---------------------------------------------------------------------------
class M3ValidacionWebpayTests(SimpleTestCase):
    def validar(self, **cambios):
        datos = {"debug": False, "ambiente": "integracion", "codigo_comercio": "", "api_key": "",
                 "permitir_integracion": False, **cambios}
        return validar_webpay(**datos)

    def test_produccion_sin_ambiente_explicito_falla(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "WEBPAY_AMBIENTE=produccion"):
            self.validar()

    def test_desarrollo_sigue_igual(self):
        self.validar(debug=True)  # DEBUG=True + integración: sin cambios para desarrollo

    def test_demo_con_permiso_explicito(self):
        self.validar(permitir_integracion=True)

    def test_produccion_sin_credenciales_falla(self):
        for codigo, clave in [("", ""), ("597012345678", ""), ("", "clave")]:
            with self.subTest(codigo=codigo, clave=bool(clave)), self.assertRaisesMessage(
                ImproperlyConfigured, "requiere WEBPAY_CODIGO_COMERCIO y WEBPAY_API_KEY"
            ):
                self.validar(ambiente="produccion", codigo_comercio=codigo, api_key=clave)

    def test_codigo_de_comercio_invalido(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "solo dígitos"):
            self.validar(ambiente="produccion", codigo_comercio="abc", api_key="x")

    def test_ambiente_desconocido(self):
        for ambiente in ("prod", "Produccion", "", "test"):
            with self.subTest(ambiente=ambiente), self.assertRaisesMessage(ImproperlyConfigured, "no es válido"):
                self.validar(ambiente=ambiente, debug=True)

    def test_produccion_valida(self):
        self.validar(ambiente="produccion", codigo_comercio="597012345678", api_key="clave-de-prueba")


def arrancar_django(**variables):
    """Arranca Django en un proceso aparte con esas variables (encima del .env)."""
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("WEBPAY_")}
    entorno.update(DJANGO_SETTINGS_MODULE="config.settings", **variables)
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup(); print('arranca')"],
        cwd=RAIZ, env=entorno, capture_output=True, text=True, timeout=60,
    )


class M3ArranqueRealTests(SimpleTestCase):
    def test_produccion_mal_configurada_no_arranca(self):
        casos = [
            {"DEBUG": "False"},
            {"DEBUG": "False", "WEBPAY_AMBIENTE": "produccion"},
            {"DEBUG": "False", "WEBPAY_AMBIENTE": "prod"},
            {"DEBUG": "False", "WEBPAY_PERMITIR_INTEGRACION": "False"},
        ]
        for variables in casos:
            with self.subTest(**variables):
                r = arrancar_django(**variables)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("ImproperlyConfigured", r.stderr)

    def test_configuraciones_validas_arrancan(self):
        casos = [
            {"DEBUG": "True"},
            {"DEBUG": "False", "WEBPAY_PERMITIR_INTEGRACION": "True"},
            {"DEBUG": "False", "WEBPAY_AMBIENTE": "produccion", "WEBPAY_CODIGO_COMERCIO": "597012345678",
             "WEBPAY_API_KEY": "clave-de-prueba"},
        ]
        for variables in casos:
            with self.subTest(**variables):
                r = arrancar_django(**variables)
                self.assertEqual(r.returncode, 0, r.stderr[-500:])


# ---------------------------------------------------------------------------
# B4: HTTPS, HSTS y check --deploy
# ---------------------------------------------------------------------------
class B4DespliegueTests(SimpleTestCase):
    def test_check_deploy_sin_advertencias_de_https(self):
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("WEBPAY_")}
        entorno.update(DEBUG="False", WEBPAY_PERMITIR_INTEGRACION="True", ALLOWED_HOSTS="tienda.example")
        r = subprocess.run([sys.executable, "manage.py", "check", "--deploy"], cwd=RAIZ, env=entorno,
                           capture_output=True, text=True, timeout=120)
        salida = r.stdout + r.stderr
        for codigo in ("W004", "W008", "W012", "W016", "W020"):
            self.assertNotIn(codigo, salida)

    def test_produccion_activa_https_y_hsts(self):
        r = arrancar_django(DEBUG="False", WEBPAY_PERMITIR_INTEGRACION="True")
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        codigo = (
            "import django, json; django.setup(); from django.conf import settings as s; "
            "print(json.dumps([s.SECURE_SSL_REDIRECT, s.SECURE_HSTS_SECONDS, s.SESSION_COOKIE_SECURE, "
            "s.CSRF_COOKIE_SECURE, s.SECURE_PROXY_SSL_HEADER]))"
        )
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("WEBPAY_")}
        entorno.update(DJANGO_SETTINGS_MODULE="config.settings", DEBUG="False", WEBPAY_PERMITIR_INTEGRACION="True")
        r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=entorno, capture_output=True, text=True)
        redirect, hsts, cookie, csrf, proxy = json.loads(r.stdout)
        self.assertTrue(redirect and cookie and csrf)
        self.assertGreater(hsts, 0)
        self.assertIsNone(proxy)  # el encabezado de proxy solo con USAR_PROXY_HTTPS=True


# ---------------------------------------------------------------------------
# CSP: la cabecera está presente y las páginas no tienen JavaScript en línea
# ---------------------------------------------------------------------------
SCRIPT_EN_LINEA = re.compile(r"<script(?![^>]*\bsrc=)(?![^>]*type=\"application/json\")[^>]*>", re.I)
MANEJADOR_EN_LINEA = re.compile(r"\son[a-z]+\s*=", re.I)
JS_EN_URL = re.compile(r"(href|src|action)\s*=\s*[\"']\s*javascript:", re.I)


class CSPTests(TestCase):
    def setUp(self):
        cat = Categoria.objects.create(nombre="Labiales")
        self.p = Producto.objects.create(nombre="Labial", precio_venta=4990, precio_costo=1, stock=5, categoria=cat)
        self.admin = get_user_model().objects.create_superuser(email="csp@am.cl", password="ClaveSegura.2026",
                                                               nombre="CSP")

    def revisar(self, respuesta, nombre):
        self.assertEqual(respuesta.status_code, 200, nombre)
        self.assertEqual(respuesta.headers.get("Content-Security-Policy"), POLITICA, nombre)
        html = respuesta.content.decode()
        self.assertIsNone(SCRIPT_EN_LINEA.search(html), f"{nombre}: <script> en línea")
        self.assertIsNone(MANEJADOR_EN_LINEA.search(html), f"{nombre}: atributo on*= en línea")
        self.assertIsNone(JS_EN_URL.search(html), f"{nombre}: URL javascript:")

    def test_tienda(self):
        for nombre in ("catalogo:inicio", "catalogo:producto_list"):
            self.revisar(self.client.get(reverse(nombre)), nombre)
        self.client.post(reverse("pedidos:carrito_agregar"), json.dumps({"producto_id": self.p.pk, "cantidad": 1}),
                         content_type="application/json")
        self.revisar(self.client.get(reverse("pedidos:checkout")), "checkout")
        crear = {"token": "tok", "url": "https://webpay3gint.transbank.cl/webpayserver/initTransaction"}
        with mock.patch("pedidos.webpay.Transaction.create", return_value=crear):
            r = self.client.post(reverse("pedidos:checkout"), {"nombre": "Ana", "email": "a@am.cl",
                                                               "metodo_envio": "retiro"})
        self.revisar(r, "webpay_redirigir")
        self.assertContains(r, "js/webpay_redirigir.js")

    def test_panel(self):
        self.revisar(self.client.get(reverse("admin:login")), "admin login")
        self.client.force_login(self.admin)
        paginas = [
            reverse("admin:index"),
            reverse("admin:catalogo_producto_changelist"),
            reverse("admin:catalogo_producto_change", args=[self.p.pk]),
            reverse("admin:catalogo_producto_add"),
            reverse("admin:pedidos_pedido_changelist"),
            reverse("admin:clientes_usuario_changelist"),
            reverse("admin:clientes_usuario_add"),
        ]
        for url in paginas:
            self.revisar(self.client.get(url), url)

    def test_modo_report_only_y_off(self):
        with self.settings(CSP_MODO="report-only"):
            r = self.client.get(reverse("catalogo:inicio"))
            self.assertIn("Content-Security-Policy-Report-Only", r.headers)
            self.assertNotIn("Content-Security-Policy", r.headers)
        with self.settings(CSP_MODO="off"):
            r = self.client.get(reverse("catalogo:inicio"))
            self.assertNotIn("Content-Security-Policy", r.headers)

    def test_otras_cabeceras(self):
        r = self.client.get(reverse("catalogo:inicio"))
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["Referrer-Policy"], "same-origin")
