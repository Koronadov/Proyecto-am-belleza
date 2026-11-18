from django.contrib.admin.apps import AdminConfig


class TiendaAdminConfig(AdminConfig):
    """django.contrib.admin usando TiendaAdminSite (ver config/admin.py)."""

    default_site = "config.admin.TiendaAdminSite"
