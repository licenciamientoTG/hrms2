"""
Management command para capturar automáticamente los faltantes del F8
"FALTANTES (Respuestas)" y guardarlos como snapshot de la semana que se
está revisando esta semana (la semana pasada, que se cierra el sábado).

Replica la acción manual del botón "Capturar faltantes ahora de F8" del
dashboard de incentivos (ver apps.incentives.views.capturar_faltantes_f8),
pensado para correr vía cron los lunes a las 11am.

Ciclo de pago: en la semana N se revisan los faltantes de la semana N-1
(que se cierra el sábado de la semana N) para pagarse en la semana N+1.
Por eso el snapshot se guarda con week_start = lunes de la semana pasada,
igual que calcula cerrar_semana_anterior.

Uso:
  python manage.py capturar_faltantes_f8
"""

from datetime import date, timedelta

from django.core.management.base import BaseCommand

from apps.incentives.faltantes_service import leer_faltantes_f8_abiertos
from apps.incentives.models import FaltanteEstacionSemanal, SemanaCerrada


class Command(BaseCommand):
    help = 'Captura los faltantes abiertos del F8 y actualiza el snapshot de la semana pasada (en revisión esta semana).'

    def handle(self, *args, **options):
        today = date.today()
        week_start = today - timedelta(days=today.weekday()) - timedelta(weeks=1)

        if SemanaCerrada.objects.filter(week_start=week_start).exists():
            self.stdout.write(f'Semana {week_start} está cerrada, no se captura.')
            return

        totales, error = leer_faltantes_f8_abiertos()
        if error:
            self.stderr.write(f'Error leyendo F8: {error}')
            return

        FaltanteEstacionSemanal.objects.filter(week_start=week_start).delete()
        FaltanteEstacionSemanal.objects.bulk_create([
            FaltanteEstacionSemanal(team_key=team_key, week_start=week_start, monto=monto)
            for team_key, monto in totales.items()
        ])

        self.stdout.write(f'Semana {week_start}: {len(totales)} estaciones actualizadas.')
