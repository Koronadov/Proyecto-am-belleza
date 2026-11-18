"""Usuarios del sistema: clientes registrados y personal (administradora / ayudante)."""

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models

ADMINISTRADORA = "Administradora"
AYUDANTE = "Ayudante"


class UsuarioManager(BaseUserManager):
    """Manager que identifica al usuario por email en vez de username."""

    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("El email es obligatorio.")
        usuario = self.model(email=self.normalize_email(email), **extra)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        if not extra["is_staff"] or not extra["is_superuser"]:
            raise ValueError("Un superusuario requiere is_staff e is_superuser en True.")
        return self.create_user(email, password, **extra)


class Usuario(AbstractUser):
    """Reemplaza Usuarios del .sql. El password hasheado y el rol los aporta Django:
    el rol vive en los grupos Administradora / Ayudante, no en una columna de texto."""

    username = None
    first_name = None
    last_name = None

    nombre = models.CharField("nombre completo", max_length=150)
    email = models.EmailField("email", unique=True)
    telefono = models.CharField("teléfono", max_length=20, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nombre"]

    objects = UsuarioManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.email})"

    def get_full_name(self):
        return self.nombre

    def get_short_name(self):
        return self.nombre.split(" ")[0] if self.nombre else self.email

    @property
    def es_administradora(self):
        return self.is_superuser or self.groups.filter(name=ADMINISTRADORA).exists()

    @property
    def es_ayudante(self):
        return self.groups.filter(name=AYUDANTE).exists()

    @property
    def puede_administrar(self):
        """Regla única para el botón Admin y para entrar a /admin/: cuenta activa de
        personal (is_staff) que además es superusuario o tiene un rol asignado."""
        if not (self.is_active and self.is_staff):
            return False
        return self.is_superuser or self.groups.filter(name__in=[ADMINISTRADORA, AYUDANTE]).exists()


class Cliente(Usuario):
    """Misma tabla que Usuario (proxy, sin columnas nuevas): en el panel separa a las
    clientas registradas en la tienda (solo lectura) del personal (sección Usuarios)."""

    class Meta:
        proxy = True
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["nombre"]


class Direccion(models.Model):
    """Direcciones guardadas de un cliente registrado (para despacho)."""

    usuario = models.ForeignKey(
        Usuario, on_delete=models.CASCADE, related_name="direcciones"
    )
    comuna = models.CharField(max_length=100)
    calle = models.CharField(max_length=150)
    numero = models.CharField(max_length=20)
    departamento = models.CharField(max_length=50, blank=True)

    class Meta:
        verbose_name = "dirección"
        verbose_name_plural = "direcciones"

    def __str__(self):
        base = f"{self.calle} {self.numero}"
        if self.departamento:
            base = f"{base}, depto. {self.departamento}"
        return f"{base}, {self.comuna}"
