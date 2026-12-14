"""Panel: «Usuarios» = el personal que entra al panel; «Clientes» = cuentas de la tienda.

- Usuarios: se crean y editan eligiendo un ROL (Administradora / Ayudante). Los grupos
  de Django siguen existiendo por debajo, pero no se muestran: el rol los asigna solo.
- Clientes y direcciones: solo se pueden ver (las clientas se registran en la tienda).
"""

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.contrib.auth.models import Group
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html

from .models import ADMINISTRADORA, AYUDANTE, Cliente, Direccion, Usuario

ROLES = [
    (ADMINISTRADORA, "Administradora — acceso a todo el panel"),
    (AYUDANTE, "Ayudante — solo productos, fotos y precios"),
]

# Los grupos se asignan con el campo «Rol»; no hace falta gestionarlos a mano.
admin.site.unregister(Group)


class CampoRol(forms.ChoiceField):
    def __init__(self, **kwargs):
        super().__init__(
            choices=ROLES,
            label="Rol",
            widget=forms.RadioSelect,
            help_text="Define qué puede hacer esta persona en el panel.",
            **kwargs,
        )


class NuevoUsuarioForm(BaseUserCreationForm):
    rol = CampoRol(initial=AYUDANTE)

    class Meta:
        model = Usuario
        fields = ("nombre", "email")


class EditarUsuarioForm(UserChangeForm):
    rol = CampoRol()

    class Meta:
        model = Usuario
        fields = ("nombre", "email", "telefono", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            actual = self.instance.groups.filter(name__in=[ADMINISTRADORA, AYUDANTE]).first()
            self.fields["rol"].initial = actual.name if actual else (
                ADMINISTRADORA if self.instance.is_superuser else AYUDANTE
            )
        self.fields["is_active"].label = "Cuenta activa"
        self.fields["is_active"].help_text = "Desmárcalo para impedir que entre, sin borrar la cuenta."


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    """Personal de la tienda (cuentas que pueden entrar al panel)."""

    form = EditarUsuarioForm
    add_form = NuevoUsuarioForm
    list_display = ("nombre", "email", "rol", "is_active", "last_login")
    list_display_links = ("nombre", "email")
    list_filter = ("is_active", "groups")
    search_fields = ("email", "nombre")
    ordering = ("nombre",)
    filter_horizontal = ()
    fieldsets = (
        (None, {"fields": ("nombre", "email", "telefono", "rol", "is_active")}),
        ("Contraseña", {"fields": ("password",)}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("nombre", "email", "rol", "password1", "password2"),
        }),
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request).filter(is_staff=True).prefetch_related("groups")
        if not request.user.is_superuser:
            # Una Administradora no ve ni puede cambiar la contraseña, el rol o el
            # estado de un superusuario (también vale para la URL directa).
            qs = qs.exclude(is_superuser=True)
        return qs

    @admin.display(description="rol")
    def rol(self, obj):
        roles = [g.name for g in obj.groups.all() if g.name in (ADMINISTRADORA, AYUDANTE)]
        if roles:
            return ", ".join(roles)
        return "Superusuario" if obj.is_superuser else "Sin rol"

    def save_model(self, request, obj, form, change):
        obj.is_staff = True  # toda cuenta creada aquí es del personal
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        grupo, _ = Group.objects.get_or_create(name=form.cleaned_data["rol"])
        usuario = form.instance
        usuario.groups.remove(*usuario.groups.filter(name__in=[ADMINISTRADORA, AYUDANTE]))
        usuario.groups.add(grupo)


class SoloLectura:
    """Se puede ver todo, pero no crear, modificar ni borrar."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class DireccionInline(SoloLectura, admin.TabularInline):
    model = Direccion
    fk_name = "usuario"
    extra = 0
    fields = ("calle", "numero", "departamento", "comuna")


@admin.register(Cliente)
class ClienteAdmin(SoloLectura, admin.ModelAdmin):
    """Clientas registradas en la tienda: solo consulta."""

    list_display = ("nombre", "email", "telefono", "total_pedidos", "date_joined")
    search_fields = ("nombre", "email", "telefono")
    ordering = ("-date_joined",)
    fields = ("nombre", "email", "telefono", "date_joined", "last_login", "pedidos")
    inlines = [DireccionInline]

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .filter(is_staff=False, is_superuser=False)
            .annotate(_pedidos=Count("pedidos"))
        )

    @admin.display(description="pedidos", ordering="_pedidos")
    def total_pedidos(self, obj):
        return obj._pedidos

    @admin.display(description="pedidos realizados")
    def pedidos(self, obj):
        if not obj._pedidos:
            return "Todavía no tiene pedidos."
        return format_html(
            '<a href="{}?q={}">Ver sus {} pedidos</a>',
            reverse("admin:pedidos_pedido_changelist"), obj.email, obj._pedidos,
        )


@admin.register(Direccion)
class DireccionAdmin(SoloLectura, admin.ModelAdmin):
    list_display = ("usuario", "calle", "numero", "departamento", "comuna")
    list_filter = ("comuna",)
    search_fields = ("usuario__email", "calle", "comuna")
