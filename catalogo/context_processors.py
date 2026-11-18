from .negocio import datos_contacto


def contacto(request):
    """Datos de contacto para el pie de página de la tienda (templates/partials/pie.html)."""
    return {"contacto": datos_contacto()}
