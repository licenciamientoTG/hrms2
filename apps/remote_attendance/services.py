from collections import defaultdict
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt

from .models import CheckLocation

EARTH_RADIUS_METERS = 6371000
WEEKLY_HOURS_CAP = Decimal('46')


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
    """
    mejor_location = None
    mejor_distancia = None

    for location in CheckLocation.objects.filter(is_active=True):
        distancia = haversine_meters(latitude, longitude, location.latitude, location.longitude)
        if mejor_distancia is None or distancia < mejor_distancia:
            mejor_distancia = distancia
            mejor_location = location

    if mejor_location is None:
        return None, None, False

    dentro_de_rango = mejor_distancia <= mejor_location.radius_meters
    return mejor_location, round(mejor_distancia), dentro_de_rango


def agrupar_entrada_salida(checks):
    """Agrupa checadas (ya ordenadas o no) por día local de `checked_at`.

    Regresa una lista de dicts: fecha, entrada (primera checada), salida
    (última checada del día; si solo hay una, entrada y salida son la misma).
    """
    por_dia = defaultdict(list)
    for check in checks:
        por_dia[check.checked_at.date()].append(check)

    resultado = []
    for fecha in sorted(por_dia.keys()):
        checks_dia = sorted(por_dia[fecha], key=lambda c: c.checked_at)
        resultado.append({
            'fecha': fecha,
            'entrada': checks_dia[0],
            'salida': checks_dia[-1],
            'checks': checks_dia,
        })
    return resultado


def horas_trabajadas_semana(checks_semana):
    """Suma horas por día (salida - entrada) de la semana y aplica el tope
    de 46h: lo que exceda el tope se descarta del cálculo, no se trunca por
    día sino sobre el total de la semana.
    """
    dias = agrupar_entrada_salida(checks_semana)
    total_segundos = 0
    for dia in dias:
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
