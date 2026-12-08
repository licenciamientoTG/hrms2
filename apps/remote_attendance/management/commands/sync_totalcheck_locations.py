from django.core.management.base import BaseCommand

from apps.remote_attendance.models import CheckLocation
from apps.remote_attendance.models_totalcheck import TcStation

ESTACION_LOCATION_TYPE_ID = 1


class Command(BaseCommand):
    help = (
        "Sincroniza las estaciones de Totalcheck (tc_locations/tc_stations, "
        "location_type_id=1) hacia el catálogo CheckLocation de Asistencia remota."
    )

    def handle(self, *args, **options):
        estaciones = (
            TcStation.objects
            .using('totalcheck')
            .select_related('location')
            .filter(active=True, location__active=True, location__location_type_id=ESTACION_LOCATION_TYPE_ID)
            .exclude(location__latitude=None)
            .exclude(location__longitude=None)
        )

        creadas = 0
        actualizadas = 0
        for estacion in estaciones:
            loc, created = CheckLocation.objects.update_or_create(
                totalcheck_station_id=estacion.id,
                defaults={
                    'name': estacion.name,
                    'latitude': estacion.location.latitude,
                    'longitude': estacion.location.longitude,
                    'source': 'totalcheck',
                    'is_active': True,
                },
            )
            if created:
                creadas += 1
            else:
                actualizadas += 1

        self.stdout.write(self.style.SUCCESS(
            f'Sincronización completa: {creadas} creadas, {actualizadas} actualizadas.'
        ))
