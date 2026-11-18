from .carrito import obtener_carrito


def carrito(request):
    """Unidades del carrito para el botón del encabezado en páginas sin script.js.
    Es perezoso: solo consulta la BD si la plantilla lo usa."""

    def unidades():
        c = obtener_carrito(request)
        return sum(c.detalles.values_list("cantidad", flat=True)) if c else 0

    return {"carrito_unidades": unidades}
