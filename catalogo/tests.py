import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Categoria, FotoProducto, Producto

MEDIA_TEMPORAL = tempfile.mkdtemp()


def imagen_png(nombre="foto.png", tamano=(20, 20)):
    buffer = io.BytesIO()
    Image.new("RGB", tamano, "pink").save(buffer, format="PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


def crear_producto(nombre="Cepillo de pelo", codigo=None, **extra):
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Cepillos", defaults={"seccion": Categoria.Seccion.CAPILAR}
    )
    datos = {"precio_costo": 1000, "precio_venta": 4990, "stock": 10}
    datos.update(extra)
    return Producto.objects.create(
        categoria=categoria, nombre=nombre, codigo_barras=codigo, **datos
    )


class CodigoBarrasTests(TestCase):
    def test_productos_existentes_sin_codigo_son_compatibles(self):
        # Varios productos sin código (NULL) no chocan con la unicidad.
        crear_producto("A")
        crear_producto("B")
        self.assertEqual(Producto.objects.filter(codigo_barras__isnull=True).count(), 2)

    def test_codigo_vacio_se_guarda_como_null(self):
        p = crear_producto("A", codigo="   ")
        p.refresh_from_db()
        self.assertIsNone(p.codigo_barras)

    def test_no_permite_codigos_duplicados(self):
        crear_producto("A", codigo="7801234567890")
        with self.assertRaises(IntegrityError):
            crear_producto("B", codigo="7801234567890")

    def test_duplicado_normalizado_tambien_se_rechaza_en_el_formulario(self):
        crear_producto("A", codigo="ABC-123")
        otro = Producto(
            categoria=Categoria.objects.get(), nombre="B", precio_costo=1,
            precio_venta=1, codigo_barras=" abc-123 ",
        )
        with self.assertRaises(ValidationError) as e:
            otro.full_clean()
        self.assertIn("codigo_barras", e.exception.message_dict)

    def test_formato_invalido(self):
        p = crear_producto("A")
        p.codigo_barras = "78$%"
        with self.assertRaises(ValidationError):
            p.full_clean()

    def test_buscar_por_codigo_devuelve_el_producto(self):
        p = crear_producto("Cepillo de pelo", codigo="7801234567890")
        r = self.client.get(reverse("catalogo:buscar"), {"q": " 7801234567890 "})
        self.assertEqual(r.status_code, 200)
        datos = r.json()["exacto"]
        self.assertEqual(datos["id"], p.pk)
        self.assertEqual(datos["precio"], 4990)
        self.assertNotIn("precio_costo", datos)

    def test_buscar_codigo_inexistente_o_inactivo(self):
        crear_producto("Oculto", codigo="11112222", activo=False)
        url = reverse("catalogo:buscar")
        for q in ("99998888", "11112222"):
            r = self.client.get(url, {"q": q}).json()
            self.assertIsNone(r["exacto"])
            self.assertEqual(r["productos"], [])
        self.assertEqual(self.client.get(url).status_code, 400)
        self.assertEqual(self.client.get(url, {"q": "a"}).status_code, 400)


class BuscadorTests(TestCase):
    def setUp(self):
        crear_producto("Bálsamo labial de lavanda", codigo="7800000000001")
        crear_producto("Labial mate rosado")
        crear_producto("Shampoo hidratante")
        crear_producto("Labial oculto", activo=False)

    def buscar(self, q):
        return self.client.get(reverse("catalogo:buscar"), {"q": q}).json()

    def test_por_nombre_sin_importar_tildes_ni_mayusculas(self):
        nombres = {p["nombre"] for p in self.buscar("LABIAL")["productos"]}
        self.assertEqual(nombres, {"Bálsamo labial de lavanda", "Labial mate rosado"})
        self.assertEqual([p["nombre"] for p in self.buscar("balsamo")["productos"]], ["Bálsamo labial de lavanda"])

    def test_varias_palabras_y_categoria(self):
        self.assertEqual([p["nombre"] for p in self.buscar("labial rosado")["productos"]], ["Labial mate rosado"])
        self.assertEqual(len(self.buscar("cepillos")["productos"]), 3)  # nombre de la categoría

    def test_codigo_escaneado_tiene_prioridad(self):
        r = self.buscar("7800000000001")
        self.assertEqual(r["exacto"]["nombre"], "Bálsamo labial de lavanda")


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class FotosTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="admin@am.cl", password="ClaveSegura.2026", nombre="Admin"
        )
        self.client.force_login(self.admin)

    def _formulario(self, producto, **extra):
        datos = {
            "nombre": producto.nombre,
            "categoria": producto.categoria_id,
            "codigo_barras": producto.codigo_barras or "",
            "descripcion": "",
            "precio_costo": "1000",
            "precio_venta": "4990",
            "stock": "10",
            "activo": "on",
            "fotos-TOTAL_FORMS": "0",
            "fotos-INITIAL_FORMS": "0",
            "recomendaciones_origen-TOTAL_FORMS": "0",
            "recomendaciones_origen-INITIAL_FORMS": "0",
        }
        datos.update(extra)
        return datos

    def test_admin_agrega_foto_principal_y_galeria(self):
        p = crear_producto()
        url = reverse("admin:catalogo_producto_change", args=[p.pk])
        datos = self._formulario(
            p,
            imagen=imagen_png("principal.png"),
            **{
                "fotos-TOTAL_FORMS": "1",
                "fotos-0-imagen": imagen_png("extra.png"),
                "fotos-0-descripcion": "Vista lateral",
                "fotos-0-orden": "1",
            },
        )
        r = self.client.post(url, datos)
        self.assertEqual(r.status_code, 302, r.content[:2000])
        p.refresh_from_db()
        self.assertTrue(p.imagen.name.startswith("productos/"))
        self.assertEqual(p.fotos.count(), 1)

        # La portada entrega ambas fotos para la galería.
        r = self.client.get(reverse("catalogo:inicio"))
        fotos = r.context["datos_tienda"]["productos"][0]["fotos"]
        self.assertEqual(len(fotos), 2)
        self.assertEqual(fotos[1]["alt"], "Vista lateral")

    def test_rechaza_formato_no_permitido(self):
        p = crear_producto()
        url = reverse("admin:catalogo_producto_change", args=[p.pk])
        gif = io.BytesIO()
        Image.new("RGB", (5, 5)).save(gif, format="GIF")
        r = self.client.post(url, self._formulario(p, imagen=SimpleUploadedFile("a.gif", gif.getvalue())))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Formato no permitido")

    def test_rechaza_archivo_que_no_es_imagen(self):
        p = crear_producto()
        url = reverse("admin:catalogo_producto_change", args=[p.pk])
        falso = SimpleUploadedFile("virus.png", b"esto no es una imagen")
        r = self.client.post(url, self._formulario(p, imagen=falso))
        self.assertEqual(r.status_code, 200)
        p.refresh_from_db()
        self.assertFalse(p.imagen)

    def test_rechaza_imagen_muy_pesada(self):
        p = crear_producto()
        grande = SimpleUploadedFile("g.png", b"0" * (5 * 1024 * 1024 + 1))
        p.imagen = grande
        with self.assertRaises(ValidationError) as e:
            p.full_clean()
        self.assertIn("5 MB", str(e.exception))

    def test_eliminar_foto_borra_el_archivo(self):
        p = crear_producto()
        foto = FotoProducto.objects.create(producto=p, imagen=imagen_png())
        storage, nombre = foto.imagen.storage, foto.imagen.name
        self.assertTrue(storage.exists(nombre))
        foto.delete()
        self.assertFalse(storage.exists(nombre))


class PortadaTests(TestCase):
    def test_portada_usa_productos_de_la_bd(self):
        crear_producto("Cepillo de pelo", destacado=True)
        crear_producto("Inactivo", activo=False)
        r = self.client.get(reverse("catalogo:inicio"))
        self.assertEqual(r.status_code, 200)
        nombres = [p["nombre"] for p in r.context["datos_tienda"]["productos"]]
        self.assertEqual(nombres, ["Cepillo de pelo"])
        self.assertContains(r, 'id="datos-tienda"')
        self.assertContains(r, "Acceder")
        self.assertNotContains(r, ">Admin<")

    def test_listado_de_productos_sigue_funcionando(self):
        crear_producto("Cepillo de pelo")
        r = self.client.get(reverse("catalogo:producto_list"))
        self.assertContains(r, "Cepillo de pelo")


class PlantillasTests(TestCase):
    def test_paginas_comparten_encabezado_y_estilos(self):
        crear_producto("Cepillo de pelo")
        for url in ("/", "/productos/", "/no-existe/"):
            r = self.client.get(url)
            self.assertContains(r, "css/styles.css", status_code=r.status_code)
            self.assertContains(r, 'class="logo"', status_code=r.status_code)
            self.assertContains(r, "Buscar productos", status_code=r.status_code)
            self.assertContains(r, "data-tema-boton", status_code=r.status_code)
            self.assertContains(r, "js/tema.js", status_code=r.status_code)
            self.assertContains(r, "AM Belleza</p>", status_code=r.status_code)

    def test_404_con_diseno_propio(self):
        r = self.client.get("/no-existe/")
        self.assertEqual(r.status_code, 404)
        self.assertTemplateUsed(r, "404.html")
        self.assertContains(r, "No encontramos esta página", status_code=404)

    def test_catalogo_filtra_por_seccion(self):
        crear_producto("Cepillo de pelo")
        rostro = Categoria.objects.create(nombre="Labiales", seccion=Categoria.Seccion.ROSTRO)
        Producto.objects.create(categoria=rostro, nombre="Labial", precio_costo=1, precio_venta=5990, stock=1)
        r = self.client.get("/productos/", {"seccion": "rostro"})
        self.assertEqual([p.nombre for p in r.context["productos"]], ["Labial"])
        self.assertContains(r, "$5.990")
        self.assertContains(r, "?producto=")
        r = self.client.get("/productos/", {"seccion": "inventada"})
        self.assertEqual(len(r.context["productos"]), 2)


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class CatalogoEjemploTests(TestCase):
    def cargar(self, *args):
        from django.core.management import call_command
        call_command("cargar_catalogo_ejemplo", *args, stdout=io.StringIO())

    def test_carga_completa_y_valida(self):
        from catalogo.management.commands.cargar_catalogo_ejemplo import PRODUCTOS
        self.cargar()
        self.assertEqual(Producto.objects.count(), len(PRODUCTOS))
        codigos = list(Producto.objects.values_list("codigo_barras", flat=True))
        self.assertEqual(len(set(codigos)), len(codigos))
        for codigo in codigos:
            digitos = [int(d) for d in codigo]
            self.assertEqual(len(codigo), 13)
            self.assertEqual(sum(d * (3 if i % 2 else 1) for i, d in enumerate(digitos)) % 10, 0, codigo)
        for p in Producto.objects.all():
            self.assertTrue(p.imagen, p.nombre)
            self.assertTrue(p.descripcion, p.nombre)
        self.assertEqual(set(Categoria.objects.values_list("seccion", flat=True)), {"capilar", "rostro", "cuerpo"})
        precios = Producto.objects.values_list("precio_venta", flat=True)
        self.assertLess(min(precios), 3000)
        self.assertGreater(max(precios), 30000)

    def test_es_idempotente_y_complementa(self):
        cepillo = Categoria.objects.create(nombre="Cepillo", seccion="capilar")
        propio = Producto.objects.create(
            categoria=cepillo, nombre="Cepillo desenredante", precio_costo=1, precio_venta=1234, stock=2
        )
        self.cargar()
        self.cargar()
        from catalogo.management.commands.cargar_catalogo_ejemplo import PRODUCTOS
        self.assertEqual(Producto.objects.count(), len(PRODUCTOS))
        self.assertFalse(Categoria.objects.filter(nombre="Cepillos").exists())  # reutiliza "Cepillo"
        propio.refresh_from_db()
        self.assertEqual((propio.precio_venta, propio.stock), (1234, 2))  # no pisa lo existente
        self.assertTrue(propio.codigo_barras and propio.imagen and propio.descripcion)

    def test_se_busca_por_codigo_de_barras(self):
        self.cargar()
        p = Producto.objects.get(nombre="Labial mate rosado")
        r = self.client.get(reverse("catalogo:buscar"), {"q": p.codigo_barras})
        self.assertEqual(r.json()["exacto"]["nombre"], "Labial mate rosado")
        self.assertTrue(r.json()["exacto"]["fotos"][0]["url"].endswith(".jpg"))


class ContactoTests(TestCase):
    def test_pie_con_contacto_en_las_paginas_de_la_tienda(self):
        for url in (reverse("catalogo:inicio"), reverse("catalogo:producto_list"), "/no-existe/"):
            r = self.client.get(url)
            self.assertContains(r, '<footer id="contacto">', status_code=r.status_code)
            self.assertContains(r, "+56 9 9292 2466", status_code=r.status_code)

    def test_admin_no_tiene_el_pie_de_contacto(self):
        admin = get_user_model().objects.create_superuser(email="adm@am.cl", password="ClaveSegura.2026", nombre="A")
        self.client.force_login(admin)
        self.assertNotContains(self.client.get("/admin/"), "9292 2466")

    def test_portada_muestra_datos_de_contacto(self):
        r = self.client.get(reverse("catalogo:inicio"))
        for texto in [
            "+56 9 9292 2466", 'href="tel:+56992922466"', "https://wa.me/56992922466?text=",
            'href="mailto:paola.rubilar@centrossercotec.cl"', "Apoquindo 7486, Local 6, Las Condes",
            "maps?q=Apoquindo%207486%2C%20Las%20Condes", "peluquería profesional",
        ]:
            self.assertContains(r, texto)


# ---------------------------------------------------------------------------
# Remediación M4: Pillow actualizado y validación del contenido real de las imágenes
# ---------------------------------------------------------------------------
from unittest import mock

import PIL

from .forms import ImagenSeguraField
from .validators import MAX_LADO_PX


def imagen(formato, nombre, tamano=(20, 20)):
    buffer = io.BytesIO()
    Image.new("RGB", tamano, "pink").save(buffer, format=formato)
    return SimpleUploadedFile(nombre, buffer.getvalue())


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class M4ImagenesTests(TestCase):
    def validar(self, archivo):
        return ImagenSeguraField().clean(archivo)

    def rechaza(self, archivo, texto):
        with self.assertRaises(ValidationError) as e:
            self.validar(archivo)
        self.assertIn(texto, " ".join(e.exception.messages))

    def test_version_de_pillow_corregida(self):
        mayor = int(PIL.__version__.split(".")[0])
        self.assertGreaterEqual(mayor, 13, PIL.__version__)

    def test_acepta_jpg_jpeg_png_y_webp_validos(self):
        for formato, nombre in [("JPEG", "a.jpg"), ("JPEG", "b.JPEG"), ("PNG", "c.png"), ("WEBP", "d.webp")]:
            with self.subTest(nombre=nombre):
                archivo = self.validar(imagen(formato, nombre))
                self.assertEqual(archivo.content_type, Image.MIME[formato])
                self.assertEqual(archivo.tell(), 0)  # listo para guardarse

    def test_rechaza_png_renombrado_a_jpg(self):
        self.rechaza(imagen("PNG", "foto.jpg"), "su contenido es PNG")

    def test_rechaza_formatos_no_permitidos_renombrados(self):
        for formato in ("TIFF", "GIF", "BMP"):
            with self.subTest(formato=formato):
                self.rechaza(imagen(formato, "foto.jpg"), "no es una imagen JPG, PNG o WEBP válida")

    def test_eps_renombrado_nunca_llega_a_ghostscript(self):
        eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n"
        with mock.patch("PIL.EpsImagePlugin.Ghostscript") as ghostscript:
            self.rechaza(SimpleUploadedFile("x.jpg", eps), "no es una imagen")
        ghostscript.assert_not_called()

    def test_rechaza_archivos_malformados(self):
        jpeg = imagen("JPEG", "a.jpg", (200, 200)).read()
        png = imagen("PNG", "a.png", (200, 200)).read()
        casos = {
            "jpeg truncado": SimpleUploadedFile("t.jpg", jpeg[: len(jpeg) // 2]),
            "png truncado": SimpleUploadedFile("t.png", png[: len(png) // 2]),
            "solo cabecera": SimpleUploadedFile("t.png", png[:40]),
            "texto": SimpleUploadedFile("t.webp", b"no soy una imagen"),
            "vacio": SimpleUploadedFile("t.jpg", b""),
        }
        for caso, archivo in casos.items():
            with self.subTest(caso=caso), self.assertRaises(ValidationError):
                self.validar(archivo)

    def test_rechaza_dimensiones_excesivas_sin_decodificar(self):
        ancho = imagen("PNG", "ancha.png", (MAX_LADO_PX + 1, 1))
        with mock.patch("PIL.ImageFile.ImageFile.load") as load:
            self.rechaza(ancho, f"máximo es {MAX_LADO_PX} px")
        load.assert_not_called()

    def test_bomba_de_descompresion(self):
        # PNG de 5000×5000 (25 MP, en el límite) pasa; uno de 5001×5000 no.
        self.validar(imagen("PNG", "ok.png", (5000, 5000)))
        self.rechaza(imagen("PNG", "bomba.png", (5001, 5000)), "máximo")

    def test_rechaza_extension_no_permitida(self):
        self.rechaza(imagen("PNG", "a.svg"), "Formato no permitido")

    def test_admin_usa_la_validacion_en_foto_principal_y_galeria(self):
        admin_ = get_user_model().objects.create_superuser(email="m4@am.cl", password="ClaveSegura.2026", nombre="A")
        self.client.force_login(admin_)
        p = crear_producto()
        url = reverse("admin:catalogo_producto_change", args=[p.pk])
        base = FotosTests._formulario(None, p)
        r = self.client.post(url, {**base, "imagen": imagen("GIF", "gif.jpg")})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "no es una imagen JPG, PNG o WEBP válida")
        r = self.client.post(url, {**base, "fotos-TOTAL_FORMS": "1", "fotos-0-imagen": imagen("PNG", "g.webp"),
                                   "fotos-0-orden": "0"})
        self.assertContains(r, "su contenido es PNG")
        p.refresh_from_db()
        self.assertFalse(p.imagen)
        self.assertEqual(p.fotos.count(), 0)
        r = self.client.post(url, {**base, "imagen": imagen("WEBP", "ok.webp")})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertTrue(p.imagen.name.endswith(".webp"))


# ---------------------------------------------------------------------------
# Remediación B3: stock desde el panel (ajuste + historial) y auditoría inmutable
# ---------------------------------------------------------------------------
from .models import HistorialInventario


class B3StockPanelTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="b3@am.cl", password="ClaveSegura.2026", nombre="Admin"
        )
        self.client.force_login(self.admin)
        self.p = crear_producto()  # stock 10

    def guardar(self, stock, mostrado):
        datos = FotosTests._formulario(None, self.p)
        datos.update({"stock": str(stock), "initial-stock": str(mostrado)})
        return self.client.post(reverse("admin:catalogo_producto_change", args=[self.p.pk]), datos)

    def test_ajuste_no_pisa_reservas_hechas_mientras_se_editaba(self):
        Producto.objects.filter(pk=self.p.pk).update(stock=8)  # una compra web reservó 2
        r = self.guardar(15, mostrado=10)  # la admin sumó 5 a lo que veía
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 13)
        h = HistorialInventario.objects.get()
        self.assertEqual((h.tipo_movimiento, h.cantidad, h.usuario), ("ajuste", 5, self.admin))

    def test_sin_tocar_el_stock_no_lo_cambia(self):
        Producto.objects.filter(pk=self.p.pk).update(stock=8)
        self.guardar(10, mostrado=10)  # cambia otra cosa, deja el stock como lo vio
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 8)
        self.assertFalse(HistorialInventario.objects.exists())

    def test_ajuste_nunca_deja_stock_negativo(self):
        Producto.objects.filter(pk=self.p.pk).update(stock=1)
        self.guardar(0, mostrado=10)  # quitó 10, pero solo quedaba 1
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 0)
        self.assertEqual(HistorialInventario.objects.get().cantidad, -1)

    def test_edicion_rapida_de_la_lista_tambien_ajusta(self):
        Producto.objects.filter(pk=self.p.pk).update(stock=8)
        datos = {
            "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-0-id": str(self.p.pk),
            "form-0-precio_venta": "4990", "form-0-stock": "12", "initial-form-0-stock": "10",
            "form-0-activo": "on", "_save": "Guardar",
        }
        r = self.client.post(reverse("admin:catalogo_producto_changelist"), datos)
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 10)  # 8 + (12 - 10)

    def test_producto_nuevo_registra_stock_inicial(self):
        datos = FotosTests._formulario(None, self.p)
        datos.update({"nombre": "Nuevo", "stock": "7"})
        self.client.post(reverse("admin:catalogo_producto_add"), datos)
        nuevo = Producto.objects.get(nombre="Nuevo")
        self.assertEqual(nuevo.stock, 7)
        self.assertEqual(HistorialInventario.objects.get(producto=nuevo).tipo_movimiento, "entrada")

    def test_historial_no_se_modifica_ni_se_borra(self):
        h = HistorialInventario.objects.create(producto=self.p, tipo_movimiento="ajuste", cantidad=1)
        url = reverse("admin:catalogo_historialinventario_change", args=[h.pk])
        self.client.post(url, {"producto": self.p.pk, "tipo_movimiento": "salida", "cantidad": 99})
        h.refresh_from_db()
        self.assertEqual(h.cantidad, 1)
        r = self.client.post(reverse("admin:catalogo_historialinventario_delete", args=[h.pk]), {"post": "yes"})
        self.assertEqual(r.status_code, 403)
        self.assertTrue(HistorialInventario.objects.filter(pk=h.pk).exists())


class BusquedaLargaTests(TestCase):
    """Auditoría 2026-12-14: la búsqueda recorre el catálogo en Python; se acota el texto."""

    def test_rechaza_busquedas_demasiado_largas(self):
        from .views import MAX_LARGO_BUSQUEDA

        r = self.client.get(reverse("catalogo:buscar"), {"q": "a" * (MAX_LARGO_BUSQUEDA + 1)})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get(reverse("catalogo:buscar"), {"q": "a" * MAX_LARGO_BUSQUEDA}).status_code, 200)
