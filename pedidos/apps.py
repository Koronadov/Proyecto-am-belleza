from django.apps import AppConfig
from django.contrib.auth.signals import user_logged_in


def _fusionar_carrito(sender, request, user, **kwargs):
    from .carrito import fusionar_carrito_invitado

    if request is not None and hasattr(request, "session"):
        fusionar_carrito_invitado(request, user)


class PedidosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'pedidos'
    verbose_name = "Pedidos"

    def ready(self):
        # Al iniciar sesión, lo agregado como invitado no se pierde.
        user_logged_in.connect(_fusionar_carrito, dispatch_uid="pedidos_fusionar_carrito")
