from datetime import timedelta
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt

from django.utils import timezone

from .models import CheckLocation, RemoteCheck

EARTH_RADIUS_METERS = 6371000
WEEKLY_HOURS_CAP = Decimal('46')
JORNADA_HORAS = 10


def haversine_meters(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = (radians(float(v)) for v in (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return EARTH_RADIUS_METERS * 2 * asin(sqrt(a))


def match_location(latitude, longitude):
    """Busca la CheckLocation activa más cercana y si cae dentro de su radio.

    Devuelve (location_o_None, distancia_metros_o_None, dentro_de_rango).
    `location` se regresa aunque esté fuera de rango (es la más cercana),
    para que la checada quede con una referencia de a qué área se acercó más.

    Si el punto cae dentro de rango de una oficina Y de una estación a la vez
    (ej. Corporativo y una estación están a unos metros una de otra), se
    prefiere la oficina: es el lugar de trabajo real del empleado, no una
    coincidencia geográfica.
    """
    mejor_location = None
    mejor_distancia = None
    mejor_office_en_rango = None
    mejor_office_distancia = None

    for location in CheckLocation.objects.filter(is_active=True):
        distancia = haversine_meters(latitude, longitude, location.latitude, location.longitude)
        if mejor_distancia is None or distancia < mejor_distancia:
            mejor_distancia = distancia
            mejor_location = location
        if location.location_type == 'office' and distancia <= location.radius_meters:
            if mejor_office_distancia is None or distancia < mejor_office_distancia:
                mejor_office_distancia = distancia
                mejor_office_en_rango = location

    if mejor_office_en_rango is not None:
        return mejor_office_en_rango, round(mejor_office_distancia), True

    if mejor_location is None:
        return None, None, False

    dentro_de_rango = mejor_distancia <= mejor_location.radius_meters
    return mejor_location, round(mejor_distancia), dentro_de_rango


def estado_checada(employee):
    """Determina si el empleado puede checar y, si puede, de qué tipo.

    Reglas:
    - Si no tiene checadas, o su última checada fue una entrada (turno
      abierto), puede checar: entrada o salida respectivamente. Cerrar un
      turno (salida) nunca se bloquea por fecha, para permitir turnos que
      cruzan la medianoche.
    - Si su última checada fue una salida (turno cerrado) el mismo día
      local de hoy, se bloquea: ya completó su entrada y salida de hoy.
    - Si esa salida fue en un día anterior, puede abrir un turno nuevo
      (entrada) hoy.

    Regresa un dict: {'tipo': 'entrada'|'salida'|None, 'bloqueado': bool,
    'motivo': str}.
    """
    ultima = RemoteCheck.objects.filter(employee=employee).order_by('-checked_at').first()

    if ultima is None:
        return {'tipo': 'entrada', 'bloqueado': False, 'motivo': ''}

    if ultima.tipo == 'entrada':
        return {'tipo': 'salida', 'bloqueado': False, 'motivo': ''}

    if timezone.localtime(ultima.checked_at).date() == timezone.localdate():
        return {
            'tipo': None, 'bloqueado': True,
            'motivo': 'Ya registraste tu entrada y salida de hoy.',
        }

    return {'tipo': 'entrada', 'bloqueado': False, 'motivo': ''}


def cerrar_turnos_vencidos(ahora=None):
    """Cierra solos los turnos abiertos cuya jornada de 10 horas ya se cumplió
    sin que el empleado haya checado salida, generando una salida automática.

    El corte se calcula por horas transcurridas desde la entrada (no por una
    hora fija del reloj como medianoche), para no cortar de más un turno que
    cruce la medianoche si algún día hay entradas después de las 2pm.

    Si el empleado sí llegó a checar salida real (aunque sea después de las
    10 horas), ese turno ya no es "el último" abierto y no se toca aquí.
    """
    ahora = ahora or timezone.now()
    limite = ahora - timedelta(hours=JORNADA_HORAS)

    candidatas = (
        RemoteCheck.objects.filter(tipo='entrada', checked_at__lte=limite)
        .select_related('employee', 'matched_location')
        .order_by('employee_id', '-checked_at')
    )

    cerrados = []
    vistos = set()
    for entrada in candidatas:
        if entrada.employee_id in vistos:
            continue
        vistos.add(entrada.employee_id)

        turno_sigue_abierto = not RemoteCheck.objects.filter(
            employee_id=entrada.employee_id, checked_at__gt=entrada.checked_at,
        ).exists()
        if not turno_sigue_abierto:
            continue

        salida = RemoteCheck.objects.create(
            employee=entrada.employee,
            tipo='salida',
            checked_at=entrada.checked_at + timedelta(hours=JORNADA_HORAS),
            latitude=entrada.latitude,
            longitude=entrada.longitude,
            matched_location=entrada.matched_location,
            distance_meters=entrada.distance_meters,
            is_out_of_range=entrada.is_out_of_range,
            is_automatic=True,
        )
        cerrados.append(salida)

    return cerrados


def agrupar_entrada_salida(checks):
    """Agrupa checadas en turnos (entrada + su salida), por tipo y no por
    día: así un turno que cruza la medianoche (entrada una noche, salida ya
    al día siguiente) queda como un solo turno en vez de partirse en dos.

    Regresa una lista de dicts: fecha (la de la entrada del turno), entrada,
    salida (None si el turno sigue abierto) y checks.
    """
    checks_ordenados = sorted(checks, key=lambda c: c.checked_at)
    resultado = []
    entrada_pendiente = None

    def _turno(entrada, salida):
        ancla = entrada or salida
        return {
            'fecha': timezone.localtime(ancla.checked_at).date(),
            'entrada': entrada,
            'salida': salida,
            'checks': [c for c in (entrada, salida) if c is not None],
        }

    for check in checks_ordenados:
        if check.tipo == 'entrada':
            if entrada_pendiente is not None:
                resultado.append(_turno(entrada_pendiente, None))
            entrada_pendiente = check
        else:
            resultado.append(_turno(entrada_pendiente, check))
            entrada_pendiente = None

    if entrada_pendiente is not None:
        resultado.append(_turno(entrada_pendiente, None))

    return resultado


def horas_trabajadas_semana(checks_semana):
    """Suma horas por día (salida - entrada) de la semana y aplica el tope
    de 46h: lo que exceda el tope se descarta del cálculo, no se trunca por
    día sino sobre el total de la semana.
    """
    dias = agrupar_entrada_salida(checks_semana)
    total_segundos = 0
    for dia in dias:
        if dia['entrada'] is None or dia['salida'] is None:
            continue
        delta = dia['salida'].checked_at - dia['entrada'].checked_at
        total_segundos += delta.total_seconds()

    horas = Decimal(total_segundos) / Decimal(3600)
    horas_computadas = min(horas, WEEKLY_HOURS_CAP)
    return {
        'dias': dias,
        'horas_brutas': horas,
        'horas_computadas': horas_computadas,
        'excedente_descartado': max(horas - WEEKLY_HOURS_CAP, Decimal('0')),
    }
