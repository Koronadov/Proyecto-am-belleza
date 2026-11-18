from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

# admin.site es TiendaAdminSite (config/admin.py): títulos de la tienda y acceso solo
# para cuentas con Usuario.puede_administrar, también si se escribe la URL directa.
urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("clientes.urls")),
    path("", include("pedidos.urls")),
    path("", include("catalogo.urls")),
]

if settings.DEBUG:
    # En producción las sirve el servidor web, no Django.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
