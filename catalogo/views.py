import unicodedata

from django.db.models import Prefetch
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.generic import ListView, TemplateView

from .models import Categoria, FotoProducto, Producto
from .validators import normalizar_codigo_barras


def pesos(valor):
    """Los precios se guardan con decimales, pero en CLP se muestran enteros."""
    return int(round(valor or 0))


def producto_a_dict(producto):
    """Datos públicos de un producto para el frontend (nunca expone precio_costo)."""
    fotos = []
    if producto.imagen:
        fotos.append({"url": producto.imagen.url, "alt": producto.nombre})
    fotos += [
        {"url": f.imagen.url, "alt": f.descripcion or producto.nombre}
        for f in producto.fotos.all()
    ]
    return {
        "id": producto.pk,
        "nombre": producto.nombre,
        "descripcion": producto.descripcion,
        "precio": pesos(producto.precio_venta),
        "stock": producto.stock,
        "categoria": producto.categoria.nombre,
        "seccion": producto.categoria.seccion,
        "codigo_barras": producto.codigo_barras or "",
        "destacado": producto.destacado,
        "fotos": fotos,
    }


def productos_publicos():
    return (
        Producto.objects.filter(activo=True)
        .select_related("categoria")
        .prefetch_related(Prefetch("fotos", queryset=FotoProducto.objects.all()))
        .order_by("nombre")
    )


# El encabezado cambia según quién inició sesión (saludo, botón Admin): esas
# páginas no se guardan en caché, para que «Atrás» tras salir no muestre la anterior.
@method_decorator(never_cache, name="dispatch")
class InicioView(TemplateView):
    """Portada de la tienda: productos y categorías vienen de la base de datos."""

    template_name = "catalogo/inicio.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["seccion_activa"] = "inicio"
        ctx["datos_tienda"] = {
            "productos": [producto_a_dict(p) for p in productos_publicos()],
            "secciones": {valor: etiqueta for valor, etiqueta in Categoria.Seccion.choices},
            "categorias": list(
                Categoria.objects.order_by("nombre").values("nombre", "seccion")
            ),
        }
        return ctx


def _sin_tildes(texto):
    """'Bálsamo LABIAL' → 'balsamo labial' (para buscar sin importar tildes ni mayúsculas)."""
    texto = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").casefold()


MAX_RESULTADOS = 24
MAX_LARGO_BUSQUEDA = 100


@require_GET
def buscar(request):
    """GET /productos/buscar/?q=...  Un solo buscador para nombre o código de barras.

    1. Si el texto es exactamente el código de barras de un producto (lo que escribe
       un lector al escanear), devuelve ese producto en «exacto».
    2. Si no, busca productos cuyo nombre o categoría contenga todas las palabras.
    """
    texto = (request.GET.get("q") or "").strip()
    if len(texto) < 2:
        return JsonResponse({"error": "Escribe al menos 2 letras para buscar."}, status=400)
    if len(texto) > MAX_LARGO_BUSQUEDA:
        # Cada búsqueda recorre el catálogo en Python: un texto enorme solo gasta CPU.
        return JsonResponse({"error": "La búsqueda es demasiado larga."}, status=400)

    productos = productos_publicos()
    codigo = normalizar_codigo_barras(texto)
    exacto = productos.filter(codigo_barras=codigo).first() if codigo else None
    if exacto:
        return JsonResponse({"exacto": producto_a_dict(exacto), "productos": [producto_a_dict(exacto)]})

    palabras = _sin_tildes(texto).split()
    encontrados = [
        p for p in productos
        if all(w in _sin_tildes(f"{p.nombre} {p.categoria.nombre}") for w in palabras)
    ][:MAX_RESULTADOS]
    return JsonResponse({"exacto": None, "productos": [producto_a_dict(p) for p in encontrados]})


@method_decorator(never_cache, name="dispatch")
class ProductoListView(ListView):
    """Catálogo completo en una página (sin JavaScript), filtrable por sección."""

    model = Producto
    template_name = "catalogo/producto_list.html"
    context_object_name = "productos"
    paginate_by = 12

    def get_seccion(self):
        seccion = self.request.GET.get("seccion", "")
        return seccion if seccion in Categoria.Seccion.values else ""

    def get_queryset(self):
        productos = productos_publicos()
        if self.get_seccion():
            productos = productos.filter(categoria__seccion=self.get_seccion())
        return productos

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["secciones"] = Categoria.Seccion.choices
        ctx["seccion"] = self.get_seccion()
        ctx["seccion_activa"] = self.get_seccion()
        return ctx
