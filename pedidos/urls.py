from django.urls import path

from . import views

app_name = "pedidos"

urlpatterns = [
    path("carrito/", views.ver_carrito, name="carrito"),
    path("carrito/agregar/", views.modificar_carrito, {"accion": "agregar"}, name="carrito_agregar"),
    path("carrito/actualizar/", views.modificar_carrito, {"accion": "actualizar"}, name="carrito_actualizar"),
    path("cuenta/pedidos/", views.mis_pedidos, name="mis_pedidos"),
    path("checkout/", views.checkout, name="checkout"),
    path("pago/webpay/retorno/", views.webpay_retorno, name="webpay_retorno"),
    path("pago/resultado/<int:pedido_id>/", views.resultado_pago, name="resultado"),
]
