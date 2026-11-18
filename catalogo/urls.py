from django.urls import path

from .views import InicioView, ProductoListView, buscar

app_name = "catalogo"

urlpatterns = [
    path("", InicioView.as_view(), name="inicio"),
    path("productos/", ProductoListView.as_view(), name="producto_list"),
    path("productos/buscar/", buscar, name="buscar"),
]
