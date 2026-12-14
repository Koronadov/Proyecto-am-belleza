"""Cancela los pedidos sin pago cuya reserva de stock venció y devuelve las unidades.

Uso:  python manage.py liberar_reservas
Pensado para cron (por ejemplo, cada 10 minutos). La tienda también lo hace sola al
confirmar un checkout o cuando una clienta pide más unidades de las disponibles.
"""

from django.core.management.base import BaseCommand

from pedidos.stock import liberar_vencidas


class Command(BaseCommand):
    help = "Devuelve al stock las reservas de pedidos sin pago vencidos."

    def handle(self, *args, **options):
        cancelados = liberar_vencidas()
        self.stdout.write(self.style.SUCCESS(f"{cancelados} pedido(s) sin pago cancelados; stock devuelto."))
