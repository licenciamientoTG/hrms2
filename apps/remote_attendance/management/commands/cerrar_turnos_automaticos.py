from django.core.management.base import BaseCommand

from apps.remote_attendance.services import cerrar_turnos_vencidos


class Command(BaseCommand):
    help = (
        "Cierra con una 'salida automática' los turnos de Asistencia remota que "
        "llevan 10 horas abiertos (entrada sin salida checada)."
    )

    def handle(self, *args, **options):
        cerrados = cerrar_turnos_vencidos()
        for salida in cerrados:
            self.stdout.write(f'Salida automática: {salida.employee} — {salida.checked_at:%Y-%m-%d %H:%M}')
        self.stdout.write(self.style.SUCCESS(f'{len(cerrados)} turno(s) cerrados automáticamente.'))
