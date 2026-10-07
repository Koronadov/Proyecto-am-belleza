from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Direccion, Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    """UserAdmin adaptado: el login es por email, no por username."""

    list_display = ("email", "nombre", "telefono", "is_staff", "is_active")
    list_filter = ("is_staff", "is_active", "groups")
    search_fields = ("email", "nombre", "telefono")
    ordering = ("nombre",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Datos personales", {"fields": ("nombre", "telefono")}),
        ("Permisos", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Fechas", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "nombre", "password1", "password2"),
        }),
    )


@admin.register(Direccion)
class DireccionAdmin(admin.ModelAdmin):
    list_display = ("usuario", "calle", "numero", "departamento", "comuna")
    list_filter = ("comuna",)
    search_fields = ("usuario__email", "calle", "comuna")
