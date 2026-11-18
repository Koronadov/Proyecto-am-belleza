from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "clientes"

urlpatterns = [
    path("cuenta/acceder/", views.acceder, name="acceder"),
    path("cuenta/registro/", views.registro, name="registro"),
    # LogoutView solo acepta POST (protegido por CSRF).
    path("cuenta/salir/", LogoutView.as_view(), name="salir"),
]
