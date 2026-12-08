from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from apps.employee.models import Employee
from apps.remote_attendance.views import PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA

GRUPO_STAFF = 'Asistencia remota - Staff'


class Command(BaseCommand):
    help = (
        "Marca con el permiso 'Modulo_asistencia_remota' a todo el personal "
        "Staff (activos, excepto OSC/Gerente De Estación/Subgerente De "
        "Estacion, definidos en apps.remote_attendance.views). Vuelve a "
        "correrlo cuando cambien puestos o haya altas/bajas."
    )

    def handle(self, *args, **options):
        permiso = Permission.objects.get(
            content_type__app_label='remote_attendance', codename='Modulo_asistencia_remota',
        )
        grupo, _ = Group.objects.get_or_create(name=GRUPO_STAFF)
        grupo.permissions.add(permiso)

        usuarios_staff = Employee.objects.filter(
            is_active=True, user__isnull=False,
        ).exclude(
            job_position__title__in=PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA,
        ).values_list('user_id', flat=True)

        grupo.user_set.set(list(usuarios_staff))

        self.stdout.write(self.style.SUCCESS(
            f"Grupo '{GRUPO_STAFF}' sincronizado con {len(usuarios_staff)} empleados Staff."
        ))
