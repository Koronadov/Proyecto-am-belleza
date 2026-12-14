from django.apps import AppConfig
from django.contrib.auth.signals import user_logged_in


def _fusionar_carrito(sender, request, user, **kwargs):
    from .carrito import fusionar_carrito_invitado
    from .views import SESION_DESCONTADOS, SESION_PEDIDOS

    if request is not None and hasattr(request, "session"):
        fusionar_carrito_invitado(request, user)
        # login() conserva los datos de una sesión anónima: sin esto, quien inicia
        # sesión en un navegador compartido vería los comprobantes del invitado
        # anterior. Sus propios pedidos los sigue viendo por ser la dueña.
        request.session.pop(SESION_PEDIDOS, None)
        request.session.pop(SESION_DESCONTADOS, None)
        # Las cuentas del panel no quedan abiertas dos semanas (auditoría 2026-12-14, N4).
        if getattr(user, "puede_administrar", False):
            from django.conf import settings

            request.session.set_expiry(settings.SESION_PERSONAL_SEGUNDOS)


class PedidosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'pedidos'
    verbose_name = "Pedidos"

    def ready(self):
        # Al iniciar sesión, lo agregado como invitado no se pierde.
        user_logged_in.connect(_fusionar_carrito, dispatch_uid="pedidos_fusionar_carrito")
