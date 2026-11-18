"""Crea los grupos Administradora y Ayudante con sus permisos.

Uso:  python manage.py crear_roles
Es idempotente: se puede volver a correr tras agregar modelos.
"""

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from clientes.models import ADMINISTRADORA, AYUDANTE

# La ayudante solo administra el catálogo: productos, precios, fotos y categorías.
# No ve pedidos, clientes ni finanzas.
PERMISOS_AYUDANTE = [
    ("catalogo", "producto", ["view", "add", "change"]),
    ("catalogo", "fotoproducto", ["view", "add", "change", "delete"]),
    ("catalogo", "categoria", ["view"]),
]


class Command(BaseCommand):
    help = "Crea/actualiza los grupos de roles Administradora y Ayudante."

    def handle(self, *args, **options):
        # Administradora: acceso total = todos los permisos existentes.
        admin_group, _ = Group.objects.get_or_create(name=ADMINISTRADORA)
        admin_group.permissions.set(Permission.objects.all())
        self.stdout.write(
            self.style.SUCCESS(
                f"{ADMINISTRADORA}: {admin_group.permissions.count()} permisos"
            )
        )

        ayudante_group, _ = Group.objects.get_or_create(name=AYUDANTE)
        permisos = []
        for app_label, modelo, acciones in PERMISOS_AYUDANTE:
            for accion in acciones:
                codename = f"{accion}_{modelo}"
                try:
                    permisos.append(
                        Permission.objects.get(
                            codename=codename,
                            content_type__app_label=app_label,
                        )
                    )
                except Permission.DoesNotExist:
                    self.stderr.write(f"Permiso no encontrado: {app_label}.{codename}")
        ayudante_group.permissions.set(permisos)
        self.stdout.write(
            self.style.SUCCESS(f"{AYUDANTE}: {len(permisos)} permisos")
        )
        self.stdout.write(
            "Recuerda marcar 'is_staff' en los usuarios para que entren a /admin/."
        )
