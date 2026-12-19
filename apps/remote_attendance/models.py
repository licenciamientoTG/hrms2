from django.conf import settings
from django.db import models
from django.utils import timezone


class CheckLocation(models.Model):
    """Catálogo de ubicaciones válidas para checar (geocerca).

    Las de tipo estación se sincronizan desde Totalcheck (tc_locations/
    tc_stations) con el comando `sync_totalcheck_locations`. Corporativo,
    Aqua y otras oficinas se capturan a mano aquí mientras Totalcheck no
    tenga esas ubicaciones registradas.
    """

    name = models.CharField('Nombre', max_length=150, unique=True)
    latitude = models.DecimalField('Latitud', max_digits=10, decimal_places=7)
    longitude = models.DecimalField('Longitud', max_digits=10, decimal_places=7)
    radius_meters = models.PositiveIntegerField(
        'Radio tolerado (metros)', default=150,
        help_text='Distancia máxima desde este punto para considerar la checada dentro de rango.',
    )
    is_active = models.BooleanField('Activa', default=True)

    location_type = models.CharField(
        'Tipo de ubicación', max_length=20,
        choices=[('office', 'Oficina'), ('station', 'Estación')],
        default='station',
        help_text='Las oficinas tienen prioridad sobre las estaciones cuando un empleado cae dentro de rango de ambas.',
    )

    source = models.CharField(
        'Origen', max_length=20,
        choices=[('totalcheck', 'Totalcheck'), ('manual', 'Manual')],
        default='manual',
    )
    totalcheck_station_id = models.IntegerField(
        'ID estación en Totalcheck', null=True, blank=True, unique=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Ubicación de checado'
        verbose_name_plural = 'Ubicaciones de checado'
        ordering = ['name']

    def __str__(self):
        return self.name


class RemoteCheck(models.Model):
    """Una checada (entrada/salida) capturada por geolocalización.

    El tipo se asigna al crear la checada según `services.siguiente_tipo()`:
    alterna entrada/salida por empleado sin importar el día, para soportar
    turnos que cruzan la medianoche (entrada en la noche, salida ya al día
    siguiente cuenta como un solo turno, no como dos checadas sueltas).
    """

    TIPO_CHOICES = [('entrada', 'Entrada'), ('salida', 'Salida')]

    employee = models.ForeignKey(
        'employee.Employee', on_delete=models.CASCADE, related_name='remote_checks',
    )
    tipo = models.CharField('Tipo', max_length=10, choices=TIPO_CHOICES, default='entrada')
    checked_at = models.DateTimeField('Fecha y hora', default=timezone.now)

    latitude = models.DecimalField('Latitud enviada', max_digits=10, decimal_places=7)
    longitude = models.DecimalField('Longitud enviada', max_digits=10, decimal_places=7)

    matched_location = models.ForeignKey(
        CheckLocation, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Ubicación detectada',
    )
    distance_meters = models.PositiveIntegerField(
        'Distancia a la ubicación detectada (m)', null=True, blank=True,
    )
    is_out_of_range = models.BooleanField('Fuera de rango', default=False)
    reason = models.TextField('Motivo (fuera de rango)', blank=True)
    is_automatic = models.BooleanField(
        'Generada automáticamente', default=False,
        help_text='Salida que el sistema cerró solo porque el empleado no checó tras 10 horas de su entrada.',
    )

    iso_year = models.PositiveSmallIntegerField(editable=False)
    week_number = models.PositiveSmallIntegerField('Semana', editable=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Checada remota'
        verbose_name_plural = 'Checadas remotas'
        ordering = ['-checked_at']
        indexes = [
            models.Index(fields=['employee', 'checked_at']),
            models.Index(fields=['iso_year', 'week_number']),
        ]
        permissions = [
            ('Modulo_asistencia_remota', 'Acceso al módulo de Asistencia remota'),
            ('ver_todas_asistencia_remota', 'Puede ver el panel admin de Asistencia remota (todos los empleados)'),
            ('export_asistencia_remota', 'Puede exportar Asistencia remota por empresa'),
        ]

    def save(self, *args, **kwargs):
        iso_year, iso_week, _ = timezone.localtime(self.checked_at).isocalendar()
        self.iso_year = iso_year
        self.week_number = iso_week
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.employee} — {self.checked_at:%Y-%m-%d %H:%M}'
