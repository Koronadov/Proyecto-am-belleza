from django.views.generic import ListView

from .models import Producto


class ProductoListView(ListView):
    """Vista mínima de humo: confirma que BD, modelos y templates responden."""

    model = Producto
    template_name = "catalogo/producto_list.html"
    context_object_name = "productos"
    paginate_by = 12

    def get_queryset(self):
        return (
            Producto.objects.filter(activo=True)
            .select_related("categoria")
            .order_by("nombre")
        )
