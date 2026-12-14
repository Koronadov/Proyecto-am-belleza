"""Panel de administración de la tienda.

- El acceso usa la misma regla que el botón «Admin» de la tienda
  (Usuario.puede_administrar), también al escribir /admin/ en la barra de direcciones.
- El inicio del panel muestra 4 pantallas grandes (Productos, Pedidos, Clientes y
  Usuarios) con botones directos y un «?» de ayuda en cada uno, pensado para
  personas sin experiencia con paneles web.
"""

from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.urls import reverse

from clientes import limites


class TiendaLoginForm(AdminAuthenticationForm):
    def clean(self):
        """Mismo límite de intentos que la ventana «Acceder» de la tienda y con los
        mismos contadores (clientes/limites.py): sin esto, /admin/login/ permitía
        adivinar contraseñas sin límite y saltarse el bloqueo de la tienda."""
        claves = limites.claves_login(self.request, self.data.get("username") or "")
        if limites.login_bloqueado(claves):
            raise ValidationError(limites.MENSAJE_BLOQUEO, code="bloqueado")
        try:
            datos = super().clean()
        except ValidationError:
            limites.registrar_fallo(claves)
            raise
        limites.registrar_exito(claves)
        return datos

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not getattr(user, "puede_administrar", False):
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )


# (app, modelo, título, descripción, icono, botones)
# botón: (acción, texto, ayuda, consulta extra) — acción "ver" = lista, "añadir" = formulario nuevo
PANTALLAS = [
    ("catalogo", "producto", "Productos", "Precios, stock, fotos y códigos de barras.", "producto", [
        ("ver", "Ver y modificar productos",
         "Abre la lista de productos. Toca uno para cambiar su precio, stock, fotos o código de barras.", ""),
        ("añadir", "Añadir producto",
         "Abre un formulario vacío para cargar un producto nuevo en la tienda.", ""),
    ]),
    ("pedidos", "pedido", "Pedidos", "Compras hechas por las clientas y su estado.", "pedido", [
        ("ver", "Ver todos los pedidos",
         "Muestra todos los pedidos. Toca uno para ver sus productos y cambiar su estado.", ""),
        ("ver", "Ver pedidos pendientes",
         "Muestra los pedidos pagados a los que todavía les falta guardar algún producto "
         "(los que no tienen todos sus productos marcados como «Listo»).", "?por_guardar=si"),
    ]),
    ("clientes", "cliente", "Clientes", "Personas registradas en la tienda (solo consulta).", "cliente", [
        ("ver", "Ver clientes",
         "Muestra las clientas registradas con sus datos, direcciones y pedidos. Solo se pueden ver.", ""),
    ]),
    ("clientes", "usuario", "Usuarios", "Personas que pueden entrar a este panel.", "usuario", [
        ("ver", "Ver y modificar usuarios",
         "Muestra al personal de la tienda. Toca a alguien para cambiar su rol o su contraseña.", ""),
        ("añadir", "Añadir usuario",
         "Crea una cuenta para que otra persona del equipo entre al panel, eligiendo su rol.", ""),
    ]),
]

# Opciones secundarias, en una fila de enlaces bajo las pantallas.
MAS_OPCIONES = [
    ("catalogo", "categoria", "Categorías", "Las categorías en que se ordenan los productos (Shampoo, Labiales…)."),
    ("catalogo", "historialinventario", "Historial de inventario", "Registro de entradas y salidas de stock."),
    ("pedidos", "movimientofinanciero", "Movimientos financieros", "Ingresos y gastos registrados."),
    ("pedidos", "carrito", "Carritos", "Productos que las clientas tienen en el carrito sin comprar todavía."),
    ("clientes", "direccion", "Direcciones", "Direcciones de despacho guardadas por las clientas (solo consulta)."),
]


class TiendaAdminSite(admin.AdminSite):
    site_header = "AM Belleza · Administración"
    site_title = "AM Belleza"
    index_title = "¿Qué quieres hacer hoy?"
    site_url = "/"
    login_form = TiendaLoginForm
    enable_nav_sidebar = False  # menos distracciones: el menú de arriba y el inicio bastan

    def has_permission(self, request):
        usuario = request.user
        return usuario.is_authenticated and getattr(usuario, "puede_administrar", False)

    def _modelo(self, app, modelo):
        for model, model_admin in self._registry.items():
            if model._meta.app_label == app and model._meta.model_name == modelo:
                return model, model_admin
        return None, None

    def pantallas(self, request):
        tarjetas = []
        for app, modelo, titulo, descripcion, icono, botones in PANTALLAS:
            model, model_admin = self._modelo(app, modelo)
            if model is None or not model_admin.has_view_or_change_permission(request):
                continue
            acciones = []
            for accion, texto, ayuda, extra in botones:
                if accion == "añadir":
                    if not model_admin.has_add_permission(request):
                        continue
                    url = reverse(f"admin:{app}_{modelo}_add")
                else:
                    url = reverse(f"admin:{app}_{modelo}_changelist") + extra
                acciones.append({"texto": texto, "ayuda": ayuda, "url": url, "principal": not acciones})
            tarjetas.append({
                "titulo": titulo,
                "descripcion": descripcion,
                "icono": icono,
                "total": model_admin.get_queryset(request).count(),
                "acciones": acciones,
            })
        return tarjetas

    def mas_opciones(self, request):
        enlaces = []
        for app, modelo, titulo, ayuda in MAS_OPCIONES:
            model, model_admin = self._modelo(app, modelo)
            if model is not None and model_admin.has_view_or_change_permission(request):
                enlaces.append({"titulo": titulo, "ayuda": ayuda, "url": reverse(f"admin:{app}_{modelo}_changelist")})
        return enlaces

    def index(self, request, extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "pantallas": self.pantallas(request),
            "mas_opciones": self.mas_opciones(request),
        }
        return super().index(request, extra_context)
