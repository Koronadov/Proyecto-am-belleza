import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogo.models import Categoria, Producto
from pedidos.models import Pedido

Usuario = get_user_model()
CLAVE = "ClaveSegura.2026"


class AccesoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.cliente = Usuario.objects.create_user(email="clienta@am.cl", password=CLAVE, nombre="Ana Pérez")
        self.admin = Usuario.objects.create_user(
            email="admin@am.cl", password=CLAVE, nombre="Admin", is_staff=True, is_superuser=True
        )

    def post(self, url, datos):
        return self.client.post(url, json.dumps(datos), content_type="application/json")

    def test_inicio_y_cierre_de_sesion(self):
        r = self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": CLAVE})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["redirigir"], "/")
        self.assertFalse(r.json()["es_admin"])
        portada = self.client.get("/")
        self.assertContains(portada, "Hola, <b>Ana</b>", html=False)
        self.assertContains(portada, "Salir")
        self.assertNotContains(portada, ">Admin<")

        self.client.post(reverse("clientes:salir"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(self.client.get("/"), "Acceder")

    def test_salir_no_acepta_get(self):
        self.client.force_login(self.cliente)
        self.assertEqual(self.client.get(reverse("clientes:salir")).status_code, 405)

    def test_credenciales_invalidas(self):
        r = self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": "mala"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"], "Correo o contraseña incorrectos.")
        self.assertNotIn("_auth_user_id", self.client.session)
        r = self.post(reverse("clientes:acceder"), {"email": "", "password": ""})
        self.assertEqual(r.status_code, 400)

    def test_bloqueo_tras_intentos_fallidos(self):
        for _ in range(5):
            self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": "mala"})
        r = self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": CLAVE})
        self.assertEqual(r.status_code, 429)

    def test_redireccion_solo_a_rutas_internas(self):
        r = self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": CLAVE, "next": "https://malo.com/"})
        self.assertEqual(r.json()["redirigir"], "/")
        self.client.logout()
        r = self.post(reverse("clientes:acceder"), {"email": "clienta@am.cl", "password": CLAVE, "next": "/cuenta/pedidos/"})
        self.assertEqual(r.json()["redirigir"], "/cuenta/pedidos/")

    def test_acceder_requiere_csrf(self):
        from django.test import Client

        c = Client(enforce_csrf_checks=True)
        r = c.post(reverse("clientes:acceder"), json.dumps({"email": "clienta@am.cl", "password": CLAVE}),
                   content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_registro_crea_cliente_normal_y_valida(self):
        r = self.post(reverse("clientes:registro"), {"nombre": "Bea", "email": "Bea@AM.cl", "password": CLAVE})
        self.assertEqual(r.status_code, 200)
        nueva = Usuario.objects.get(email="bea@am.cl")
        self.assertFalse(nueva.is_staff)
        self.assertEqual(int(self.client.session["_auth_user_id"]), nueva.pk)

        self.client.logout()
        r = self.post(reverse("clientes:registro"), {"nombre": "Bea", "email": "bea@am.cl", "password": CLAVE})
        self.assertIn("Ya existe", r.json()["error"])
        r = self.post(reverse("clientes:registro"), {"nombre": "X", "email": "x@am.cl", "password": "123"})
        self.assertEqual(r.status_code, 400)

    def test_admin_ve_boton_admin(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/"), ">Admin<")


class BotonAdminTests(TestCase):
    """El botón y el panel usan la misma regla: Usuario.puede_administrar."""

    def setUp(self):
        from django.core.management import call_command
        import io
        call_command("crear_roles", stdout=io.StringIO())

    def crear(self, email, grupo=None, **extra):
        from django.contrib.auth.models import Group
        u = Usuario.objects.create_user(email=email, password=CLAVE, nombre="X", **extra)
        if grupo:
            u.groups.add(Group.objects.get(name=grupo))
        return u

    def ve_admin(self, usuario):
        self.client.logout()
        if usuario:
            self.client.force_login(usuario)
        boton = ">Admin<" in self.client.get("/").content.decode()
        for url in ("/cuenta/pedidos/", "/productos/"):
            if usuario or url == "/productos/":
                self.assertEqual(boton, ">Admin<" in self.client.get(url).content.decode(), url)
        panel = self.client.get("/admin/").status_code == 200
        self.assertEqual(boton, panel, "el botón y el panel deben coincidir")
        return boton

    def test_quien_ve_el_boton(self):
        from clientes.models import ADMINISTRADORA, AYUDANTE
        self.assertFalse(self.ve_admin(None))
        self.assertFalse(self.ve_admin(self.crear("cliente@am.cl")))
        # is_staff marcado por error pero sin rol: ni botón ni panel.
        self.assertFalse(self.ve_admin(self.crear("staff@am.cl", is_staff=True)))
        # Rol asignado pero sin is_staff: tampoco.
        self.assertFalse(self.ve_admin(self.crear("sinstaff@am.cl", ADMINISTRADORA)))
        self.assertFalse(self.ve_admin(self.crear("inactiva@am.cl", ADMINISTRADORA, is_staff=True, is_active=False)))
        self.assertTrue(self.ve_admin(self.crear("adm@am.cl", ADMINISTRADORA, is_staff=True)))
        self.assertTrue(self.ve_admin(self.crear("ayu@am.cl", AYUDANTE, is_staff=True)))
        self.assertTrue(self.ve_admin(Usuario.objects.create_superuser(email="su@am.cl", password=CLAVE, nombre="S")))

    def test_staff_sin_rol_no_entra_al_panel_por_url(self):
        self.client.force_login(self.crear("staff@am.cl", is_staff=True))
        for url in ("/admin/", "/admin/pedidos/pedido/", "/admin/catalogo/producto/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/admin/login/", r["Location"])
        r = self.client.post("/admin/login/", {"username": "staff@am.cl", "password": CLAVE})
        self.assertEqual(r.status_code, 200)

    def test_paginas_con_sesion_no_se_guardan_en_cache(self):
        for url in ("/", "/productos/"):
            self.assertIn("no-store", self.client.get(url)["Cache-Control"])


class PermisosTests(TestCase):
    def setUp(self):
        self.cliente = Usuario.objects.create_user(email="clienta@am.cl", password=CLAVE, nombre="Ana")
        self.admin = Usuario.objects.create_superuser(email="admin@am.cl", password=CLAVE, nombre="Admin")

    def test_usuario_normal_no_entra_al_admin_ni_por_url(self):
        self.client.force_login(self.cliente)
        for url in ["/admin/", "/admin/pedidos/pedido/", "/admin/catalogo/producto/add/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/admin/login/", r["Location"])

    def test_usuario_normal_no_puede_iniciar_sesion_en_el_panel(self):
        r = self.client.post("/admin/login/", {"username": "clienta@am.cl", "password": CLAVE})
        self.assertEqual(r.status_code, 200)  # vuelve al formulario con error
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_administrador_entra_al_panel(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get("/admin/pedidos/pedido/").status_code, 200)

    def test_ruta_privada_mis_pedidos(self):
        r = self.client.get(reverse("pedidos:mis_pedidos"))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/?acceder=1"))
        self.assertIn("next=", r["Location"])

        cat = Categoria.objects.create(nombre="Cepillos")
        Producto.objects.create(categoria=cat, nombre="Cepillo", precio_costo=1, precio_venta=1)
        Pedido.objects.create(usuario=self.cliente, nombre_comprador="Ana", email_comprador="a@am.cl", metodo_envio="retiro")
        Pedido.objects.create(usuario=self.admin, nombre_comprador="Otra", email_comprador="o@am.cl", metodo_envio="retiro")
        self.client.force_login(self.cliente)
        r = self.client.get(reverse("pedidos:mis_pedidos"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["pedidos"]), 1)  # solo los propios


class PlantillaPanelTests(TestCase):
    def test_login_del_panel_con_diseno_de_la_tienda(self):
        r = self.client.get("/admin/login/")
        self.assertContains(r, "Acceder al panel")
        self.assertContains(r, "css/admin.css")
        self.assertContains(r, "Volver a la tienda")
        self.assertNotContains(r, "dark_mode.css")

    def test_panel_con_encabezado_de_la_tienda(self):
        admin = Usuario.objects.create_superuser(email="admin@am.cl", password=CLAVE, nombre="Admin AM")
        self.client.force_login(admin)
        r = self.client.get("/admin/catalogo/producto/")
        self.assertContains(r, 'class="logo"')
        self.assertContains(r, "Hola, <b>Admin</b>", html=False)
        self.assertContains(r, ">Ver tienda<")
        self.assertContains(r, 'class="menu-panel"')
        # El acceso directo de la sección actual queda marcado.
        self.assertContains(r, 'href="/admin/catalogo/producto/" class="on"')


class InicioPanelTests(TestCase):
    """Inicio del panel con 4 pantallas, «?» de ayuda, Usuarios y Clientes."""

    def setUp(self):
        import io
        from django.core.management import call_command
        call_command("crear_roles", stdout=io.StringIO())
        self.admin = Usuario.objects.create_superuser(email="admin@am.cl", password=CLAVE, nombre="Admin")
        self.clienta = Usuario.objects.create_user(email="ana@am.cl", password=CLAVE, nombre="Ana")
        self.client.force_login(self.admin)

    def test_cuatro_pantallas_con_botones_y_ayuda(self):
        r = self.client.get("/admin/")
        self.assertEqual([p["titulo"] for p in r.context["pantallas"]], ["Productos", "Pedidos", "Clientes", "Usuarios"])
        for url in ("/admin/catalogo/producto/", "/admin/catalogo/producto/add/", "/admin/pedidos/pedido/",
                    "/admin/pedidos/pedido/?por_guardar=si", "/admin/clientes/cliente/",
                    "/admin/clientes/usuario/", "/admin/clientes/usuario/add/"):
            self.assertContains(r, f'href="{url}"')
        self.assertNotContains(r, 'href="/admin/clientes/cliente/add/"')  # clientes: solo ver
        botones = sum(len(p["acciones"]) for p in r.context["pantallas"])
        self.assertGreaterEqual(r.content.decode().count('class="ayuda"'), botones)
        self.assertContains(r, "data-tema-boton")
        self.assertNotContains(r, "Grupos")

    def test_ayudante_solo_ve_productos(self):
        from django.contrib.auth.models import Group
        from clientes.models import AYUDANTE
        ayu = Usuario.objects.create_user(email="ayu@am.cl", password=CLAVE, nombre="Ayu", is_staff=True)
        ayu.groups.add(Group.objects.get(name=AYUDANTE))
        self.client.force_login(ayu)
        r = self.client.get("/admin/")
        self.assertEqual([p["titulo"] for p in r.context["pantallas"]], ["Productos"])

    def test_grupos_ya_no_aparece(self):
        self.assertEqual(self.client.get("/admin/auth/group/").status_code, 404)

    def test_anadir_usuario_con_rol(self):
        r = self.client.post("/admin/clientes/usuario/add/", {
            "nombre": "Bea Ayudante", "email": "bea@am.cl", "rol": "Ayudante",
            "password1": "OtraClave.2026", "password2": "OtraClave.2026",
        })
        self.assertEqual(r.status_code, 302, r.content[:3000])
        bea = Usuario.objects.get(email="bea@am.cl")
        self.assertTrue(bea.is_staff and bea.puede_administrar)
        self.assertEqual(list(bea.groups.values_list("name", flat=True)), ["Ayudante"])
        # Cambiar el rol reemplaza el anterior.
        r = self.client.post(f"/admin/clientes/usuario/{bea.pk}/change/", {
            "nombre": "Bea", "email": "bea@am.cl", "telefono": "", "rol": "Administradora", "is_active": "on",
        })
        self.assertEqual(r.status_code, 302, r.content[:3000])
        self.assertEqual(list(bea.groups.values_list("name", flat=True)), ["Administradora"])

    def test_usuarios_lista_solo_personal(self):
        r = self.client.get("/admin/clientes/usuario/")
        self.assertContains(r, "admin@am.cl")
        self.assertNotContains(r, "ana@am.cl")

    def test_clientes_y_direcciones_solo_lectura(self):
        from clientes.models import Direccion
        Direccion.objects.create(usuario=self.clienta, comuna="Ñuñoa", calle="Av. Grecia", numero="1234")
        r = self.client.get("/admin/clientes/cliente/")
        self.assertContains(r, "ana@am.cl")
        self.assertNotContains(r, "admin@am.cl")
        r = self.client.get(f"/admin/clientes/cliente/{self.clienta.pk}/change/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Av. Grecia")
        self.assertNotContains(r, 'name="_save"')
        self.assertEqual(self.client.get("/admin/clientes/cliente/add/").status_code, 403)
        self.assertEqual(self.client.post(f"/admin/clientes/cliente/{self.clienta.pk}/change/", {"nombre": "X"}).status_code, 403)
        self.assertEqual(self.client.get("/admin/clientes/direccion/add/").status_code, 403)

    def test_botones_de_guardar_con_ayuda(self):
        r = self.client.get("/admin/catalogo/producto/add/")
        self.assertContains(r, "Guarda los cambios y vuelve a la lista.")
        self.assertContains(r, 'name="_save"')


# ---------------------------------------------------------------------------
# Remediación B2: límites de intentos de inicio de sesión y de registro
# ---------------------------------------------------------------------------
from . import views as vistas_clientes


class B2LimitesTests(TestCase):
    def setUp(self):
        cache.clear()
        Usuario.objects.create_user(email="ana@am.cl", password=CLAVE, nombre="Ana")
        Usuario.objects.create_user(email="bea@am.cl", password=CLAVE, nombre="Bea")

    def acceder(self, email, password, ip="10.0.0.1"):
        return self.client.post(reverse("clientes:acceder"), json.dumps({"email": email, "password": password}),
                                content_type="application/json", REMOTE_ADDR=ip)

    def test_ataque_distribuido_contra_un_correo(self):
        for i in range(vistas_clientes.MAX_INTENTOS_CORREO):
            self.acceder("ana@am.cl", "mala", ip=f"10.0.1.{i}")  # una IP distinta cada vez
        self.assertEqual(self.acceder("ana@am.cl", CLAVE, ip="10.0.2.1").status_code, 429)
        self.assertEqual(self.acceder("bea@am.cl", CLAVE, ip="10.0.2.1").status_code, 200)

    def test_password_spraying_desde_una_ip(self):
        for i in range(vistas_clientes.MAX_INTENTOS_IP):
            self.acceder(f"usuario{i}@am.cl", "Verano2026")  # muchos correos, misma IP
        self.assertEqual(self.acceder("bea@am.cl", CLAVE).status_code, 429)
        self.assertEqual(self.acceder("bea@am.cl", CLAVE, ip="10.9.9.9").status_code, 200)

    def test_correo_en_mayusculas_cuenta_igual(self):
        for _ in range(vistas_clientes.MAX_INTENTOS):
            self.acceder("ANA@am.cl", "mala")
        self.assertEqual(self.acceder("ana@am.cl", CLAVE).status_code, 429)

    def test_login_correcto_reinicia_los_contadores_del_correo(self):
        for _ in range(vistas_clientes.MAX_INTENTOS - 1):
            self.acceder("ana@am.cl", "mala")
        self.assertEqual(self.acceder("ana@am.cl", CLAVE).status_code, 200)
        self.client.post(reverse("clientes:salir"))
        self.acceder("ana@am.cl", "mala")
        self.assertEqual(self.acceder("ana@am.cl", CLAVE).status_code, 200)

    def test_registro_limitado_por_ip(self):
        for i in range(vistas_clientes.MAX_REGISTROS_IP):
            self.client.post(reverse("clientes:registro"),
                             json.dumps({"nombre": "X", "email": f"x{i}@am.cl", "password": CLAVE}),
                             content_type="application/json", REMOTE_ADDR="10.0.0.5")
            self.client.logout()
        r = self.client.post(reverse("clientes:registro"),
                             json.dumps({"nombre": "X", "email": "ana@am.cl", "password": CLAVE}),
                             content_type="application/json", REMOTE_ADDR="10.0.0.5")
        self.assertEqual(r.status_code, 429)
        self.assertNotIn("Ya existe", r.json()["error"])  # ya no sirve para enumerar


# ---------------------------------------------------------------------------
# Remediación B3: una Administradora no administra superusuarios
# ---------------------------------------------------------------------------
from django.contrib.auth.models import Group

from .models import ADMINISTRADORA


class B3SuperusuariosTests(TestCase):
    def setUp(self):
        self.super = Usuario.objects.create_superuser(email="root@am.cl", password=CLAVE, nombre="Root")
        self.adm = Usuario.objects.create_user(email="adm@am.cl", password=CLAVE, nombre="Adm", is_staff=True)
        grupo, _ = Group.objects.get_or_create(name=ADMINISTRADORA)
        from django.contrib.auth.models import Permission
        grupo.permissions.set(Permission.objects.all())
        self.adm.groups.add(grupo)
        self.client.force_login(self.adm)

    def test_no_ve_ni_edita_superusuarios(self):
        lista = self.client.get(reverse("admin:clientes_usuario_changelist"))
        self.assertNotContains(lista, "root@am.cl")
        self.assertContains(lista, "adm@am.cl")
        r = self.client.get(reverse("admin:clientes_usuario_change", args=[self.super.pk]))
        self.assertNotEqual(r.status_code, 200)
        r = self.client.post(f"/admin/clientes/usuario/{self.super.pk}/password/",
                             {"password1": "Nueva.Clave.2026", "password2": "Nueva.Clave.2026"})
        self.assertNotEqual(r.status_code, 302)
        self.super.refresh_from_db()
        self.assertTrue(self.super.check_password(CLAVE))

    def test_superusuario_si_ve_a_todos(self):
        self.client.force_login(self.super)
        self.assertContains(self.client.get(reverse("admin:clientes_usuario_changelist")), "root@am.cl")


# ---------------------------------------------------------------------------
# Auditoría 2026-12-14
# N1: /admin/login/ comparte el límite de intentos con la tienda
# N2: IP real del cliente detrás de un proxy de confianza
# N4: las sesiones del panel expiran antes que las de las clientas
# ---------------------------------------------------------------------------
from django.test import override_settings

from . import limites


class N1LimiteLoginPanelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = Usuario.objects.create_superuser(email="jefa@am.cl", password=CLAVE, nombre="Jefa")

    def login_panel(self, password, ip="10.0.0.1"):
        return self.client.post(reverse("admin:login"), {"username": "jefa@am.cl", "password": password},
                                REMOTE_ADDR=ip)

    def acceder_tienda(self, password, ip="10.0.0.1"):
        return self.client.post(reverse("clientes:acceder"),
                                json.dumps({"email": "jefa@am.cl", "password": password}),
                                content_type="application/json", REMOTE_ADDR=ip)

    def esta_dentro(self):
        return "_auth_user_id" in self.client.session

    def test_panel_bloquea_tras_los_intentos_fallidos(self):
        for _ in range(limites.MAX_INTENTOS):
            self.assertEqual(self.login_panel("mala").status_code, 200)
        r = self.login_panel(CLAVE)  # contraseña correcta, pero bloqueada
        self.assertContains(r, "Demasiados intentos")
        self.assertFalse(self.esta_dentro())

    def test_bloqueo_de_la_tienda_vale_en_el_panel(self):
        for _ in range(limites.MAX_INTENTOS):
            self.acceder_tienda("mala")
        self.assertContains(self.login_panel(CLAVE), "Demasiados intentos")
        self.assertFalse(self.esta_dentro())

    def test_bloqueo_del_panel_vale_en_la_tienda(self):
        for _ in range(limites.MAX_INTENTOS):
            self.login_panel("mala")
        self.assertEqual(self.acceder_tienda(CLAVE).status_code, 429)

    def test_ataque_distribuido_contra_el_panel(self):
        for i in range(limites.MAX_INTENTOS_CORREO):
            self.login_panel("mala", ip=f"10.0.1.{i}")
        self.assertContains(self.login_panel(CLAVE, ip="10.0.2.1"), "Demasiados intentos")

    def test_login_correcto_en_el_panel_reinicia_el_contador(self):
        for _ in range(limites.MAX_INTENTOS - 1):
            self.login_panel("mala")
        self.assertEqual(self.login_panel(CLAVE).status_code, 302)
        self.assertTrue(self.esta_dentro())
        self.client.logout()
        self.login_panel("mala")
        self.assertEqual(self.login_panel(CLAVE).status_code, 302)

    def test_cuenta_sin_acceso_al_panel_cuenta_como_fallo(self):
        Usuario.objects.create_user(email="clienta@am.cl", password=CLAVE, nombre="C")
        for _ in range(limites.MAX_INTENTOS):
            self.client.post(reverse("admin:login"), {"username": "clienta@am.cl", "password": CLAVE},
                             REMOTE_ADDR="10.0.0.1")
        r = self.client.post(reverse("clientes:acceder"),
                             json.dumps({"email": "clienta@am.cl", "password": CLAVE}),
                             content_type="application/json", REMOTE_ADDR="10.0.0.1")
        self.assertEqual(r.status_code, 429)


class N2IpClienteTests(TestCase):
    def setUp(self):
        cache.clear()

    def peticion(self, remota, reenviada=None):
        from django.test import RequestFactory

        extra = {"REMOTE_ADDR": remota}
        if reenviada is not None:
            extra["HTTP_X_FORWARDED_FOR"] = reenviada
        return RequestFactory().get("/", **extra)

    def test_sin_proxy_se_ignora_x_forwarded_for(self):
        # Un atacante no puede cambiar de «IP» enviando la cabecera.
        self.assertEqual(limites.ip_cliente(self.peticion("203.0.113.9", "1.2.3.4")), "203.0.113.9")

    @override_settings(PROXIES_DE_CONFIANZA=1)
    def test_con_un_proxy_usa_la_ip_que_agrega_el_proxy(self):
        # El cliente envía «1.2.3.4» falso; nginx agrega la IP real al final.
        r = self.peticion("127.0.0.1", "1.2.3.4, 198.51.100.7")
        self.assertEqual(limites.ip_cliente(r), "198.51.100.7")

    @override_settings(PROXIES_DE_CONFIANZA=2)
    def test_con_dos_proxies(self):
        r = self.peticion("10.0.0.2", "1.2.3.4, 198.51.100.7, 10.0.0.1")
        self.assertEqual(limites.ip_cliente(r), "198.51.100.7")

    @override_settings(PROXIES_DE_CONFIANZA=1)
    def test_con_proxy_pero_sin_cabecera_usa_remote_addr(self):
        self.assertEqual(limites.ip_cliente(self.peticion("127.0.0.1")), "127.0.0.1")

    @override_settings(PROXIES_DE_CONFIANZA=1)
    def test_contadores_por_ip_real_detras_del_proxy(self):
        Usuario.objects.create_user(email="ana@am.cl", password=CLAVE, nombre="Ana")
        for i in range(limites.MAX_INTENTOS_IP):
            self.client.post(reverse("clientes:acceder"),
                             json.dumps({"email": f"u{i}@am.cl", "password": "x"}),
                             content_type="application/json",
                             REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="198.51.100.7")
        # La IP atacante queda bloqueada, pero no el resto de las clientas (mismo proxy).
        r = self.client.post(reverse("clientes:acceder"),
                             json.dumps({"email": "ana@am.cl", "password": CLAVE}),
                             content_type="application/json",
                             REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="198.51.100.8")
        self.assertEqual(r.status_code, 200)


class N4SesionPersonalTests(TestCase):
    def setUp(self):
        cache.clear()

    def entrar(self, email, staff):
        crear = Usuario.objects.create_superuser if staff else Usuario.objects.create_user
        crear(email=email, password=CLAVE, nombre="X")
        self.client.post(reverse("clientes:acceder"), json.dumps({"email": email, "password": CLAVE}),
                         content_type="application/json")
        return self.client.session

    @override_settings(SESION_PERSONAL_SEGUNDOS=3600)
    def test_sesion_del_personal_expira_antes(self):
        self.assertEqual(self.entrar("jefa@am.cl", staff=True).get_expiry_age(), 3600)

    @override_settings(SESION_PERSONAL_SEGUNDOS=3600)
    def test_sesion_de_clienta_sin_cambios(self):
        from django.conf import settings

        self.assertEqual(self.entrar("ana@am.cl", staff=False).get_expiry_age(), settings.SESSION_COOKIE_AGE)
