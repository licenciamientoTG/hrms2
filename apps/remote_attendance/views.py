import json
from collections import defaultdict
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.employee.models import Employee

from .models import CheckLocation, RemoteCheck
from .services import estado_checada, horas_trabajadas_semana, match_location

PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA = {
    'Oficial de Servicio al Cliente',
    'Gerente De Estación',
    'SubGerente De Estacion',
}


def _employee_requerido(request):
    return get_object_or_404(Employee, user=request.user)


def _puede_checar(employee):
    return not (employee.job_position and employee.job_position.title in PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA)


def _agrupar_en_turnos(checks_del_empleado):
    """Recibe las checadas de UN empleado ordenadas de más reciente a más
    antigua y las agrupa en turnos: [salida, entrada] si el turno ya se
    cerró, o [entrada] sola si sigue abierto.

    Como el tipo alterna entrada/salida por empleado (ver `RemoteCheck`),
    en ese orden una salida siempre va seguida de su propia entrada; solo
    la checada más reciente de un empleado puede quedar "suelta" (turno
    abierto).
    """
    grupos = []
    i = 0
    n = len(checks_del_empleado)
    while i < n:
        c = checks_del_empleado[i]
        tiene_su_entrada_despues = (
            c.tipo == 'salida'
            and i + 1 < n
            and checks_del_empleado[i + 1].tipo == 'entrada'
        )
        if tiene_su_entrada_despues:
            grupos.append([c, checks_del_empleado[i + 1]])
            i += 2
        else:
            grupos.append([c])
            i += 1
    return grupos


def _ordenar_por_turno(checks_recientes):
    """Agrupa las checadas en turnos (por empleado) y regresa una sola
    lista aplanada, ordenada por el checado más reciente de cada turno —
    sin importar de qué empleado sea — con `fila_oscura` asignado para que
    la plantilla pinte juntas las dos filas de un mismo turno, alternando
    el tono entre turno y turno.
    """
    por_empleado = defaultdict(list)
    for c in checks_recientes:
        por_empleado[c.employee_id].append(c)

    turnos = []
    for checks_empleado in por_empleado.values():
        checks_empleado.sort(key=lambda c: c.checked_at, reverse=True)
        turnos.extend(_agrupar_en_turnos(checks_empleado))

    turnos.sort(key=lambda grupo: grupo[0].checked_at, reverse=True)

    checks = []
    oscura = True
    for grupo in turnos:
        for c in grupo:
            c.fila_oscura = oscura
            checks.append(c)
        oscura = not oscura
    return checks


def _geocercas_json():
    return json.dumps([
        {
            'name': loc.name,
            'lat': float(loc.latitude),
            'lng': float(loc.longitude),
            'radius': loc.radius_meters,
            'type': loc.location_type,
        }
        for loc in CheckLocation.objects.filter(is_active=True)
    ])


@login_required
def remote_attendance_dashboard(request):
    if request.user.is_staff:
        return redirect('remote_attendance_dashboard_admin')
    return redirect('remote_attendance_dashboard_user')


@login_required
def remote_attendance_dashboard_user(request):
    employee = _employee_requerido(request)

    if not request.user.has_perm('remote_attendance.Modulo_asistencia_remota') or not _puede_checar(employee):
        messages.error(request, 'Tu puesto no aplica para Asistencia remota.')
        return redirect('home')

    hoy = timezone.localdate()
    inicio_semana = hoy - timedelta(days=hoy.isoweekday() - 1)
    fin_semana = inicio_semana + timedelta(days=6)

    checks_semana = list(
        RemoteCheck.objects.filter(
            employee=employee,
            checked_at__date__gte=inicio_semana,
            checked_at__date__lte=fin_semana,
        ).order_by('checked_at')
    )
    resumen_semana = horas_trabajadas_semana(checks_semana) if checks_semana else None
    estado = estado_checada(employee)

    return render(request, 'remote_attendance/user/dashboard.html', {
        'resumen_semana': resumen_semana,
        'checks_hoy': [c for c in checks_semana if timezone.localtime(c.checked_at).date() == hoy],
        'proximo_tipo': estado['tipo'],
        'checada_bloqueada': estado['bloqueado'],
        'motivo_bloqueo': estado['motivo'],
        'geocercas_json': _geocercas_json(),
    })


@login_required
@require_POST
def registrar_checada(request):
    employee = _employee_requerido(request)

    if not request.user.has_perm('remote_attendance.Modulo_asistencia_remota') or not _puede_checar(employee):
        return JsonResponse({'ok': False, 'error': 'Tu puesto no aplica para Asistencia remota.'}, status=403)

    estado = estado_checada(employee)
    if estado['bloqueado']:
        return JsonResponse({'ok': False, 'error': estado['motivo']}, status=400)

    try:
        latitude = float(request.POST.get('latitude'))
        longitude = float(request.POST.get('longitude'))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'No se recibió una ubicación válida del dispositivo.'}, status=400)

    reason = (request.POST.get('reason') or '').strip()

    location, distancia, dentro_de_rango = match_location(latitude, longitude)

    if not dentro_de_rango and not reason:
        return JsonResponse({
            'ok': False,
            'error': 'Tu checada quedó fuera de rango. Indica el motivo para poder registrarla.',
            'fuera_de_rango': True,
        }, status=400)

    check = RemoteCheck.objects.create(
        employee=employee,
        tipo=estado['tipo'],
        latitude=latitude,
        longitude=longitude,
        matched_location=location,
        distance_meters=distancia,
        is_out_of_range=not dentro_de_rango,
        reason=reason if not dentro_de_rango else '',
    )

    return JsonResponse({
        'ok': True,
        'tipo': check.tipo,
        'checked_at': timezone.localtime(check.checked_at).strftime('%I:%M:%S %p'),
        'location': location.name if location else None,
        'fuera_de_rango': check.is_out_of_range,
    })


@login_required
@permission_required('remote_attendance.ver_todas_asistencia_remota', raise_exception=True)
def remote_attendance_dashboard_admin(request):
    empresas = (
        Employee.objects.exclude(company__isnull=True).exclude(company='')
        .order_by('company').values_list('company', flat=True).distinct()
    )

    empresa_sel = request.GET.get('company') or ''
    try:
        dia = date.fromisoformat(request.GET.get('dia') or '')
    except ValueError:
        dia = timezone.localdate()

    checks = RemoteCheck.objects.select_related('employee', 'matched_location').filter(
        checked_at__date=dia,
    )
    if empresa_sel:
        checks = checks.filter(employee__company=empresa_sel)

    checks_recientes = list(checks.order_by('-checked_at'))
    checks = _ordenar_por_turno(checks_recientes)

    checks_data = [
        {
            'employee': str(c.employee),
            'tipo': 'Salida automática' if c.is_automatic else c.get_tipo_display(),
            'lat': float(c.latitude),
            'lng': float(c.longitude),
            'checked_at': timezone.localtime(c.checked_at).strftime('%Y-%m-%d %I:%M %p'),
            'location': c.matched_location.name if c.matched_location else None,
            'distance': c.distance_meters,
            'fuera_de_rango': c.is_out_of_range,
        }
        for c in checks
    ]

    contexto = {
        'empresas': empresas,
        'empresa_sel': empresa_sel,
        'dia': dia.isoformat(),
        'dia_anterior': (dia - timedelta(days=1)).isoformat(),
        'dia_siguiente': (dia + timedelta(days=1)).isoformat(),
        'hoy': timezone.localdate().isoformat(),
        'checks': checks,
    }

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({
            'tabla_html': render_to_string('remote_attendance/admin/_tabla.html', contexto, request=request),
            'checks_json': checks_data,
            'dia': contexto['dia'],
            'dia_anterior': contexto['dia_anterior'],
            'dia_siguiente': contexto['dia_siguiente'],
            'hoy': contexto['hoy'],
        })

    contexto['checks_json'] = json.dumps(checks_data)
    contexto['geocercas_json'] = _geocercas_json()
    return render(request, 'remote_attendance/admin/dashboard.html', contexto)


@login_required
@permission_required('remote_attendance.export_asistencia_remota', raise_exception=True)
def exportar_checadas_excel(request):
    import csv

    empresa_sel = request.GET.get('company') or ''
    fecha_inicio = request.GET.get('fecha_inicio') or str(timezone.localdate() - timedelta(days=7))
    fecha_fin = request.GET.get('fecha_fin') or str(timezone.localdate())

    checks = RemoteCheck.objects.select_related('employee', 'matched_location').filter(
        checked_at__date__gte=fecha_inicio, checked_at__date__lte=fecha_fin,
    )
    if empresa_sel:
        checks = checks.filter(employee__company=empresa_sel)
    checks = checks.order_by('employee__last_name', 'checked_at')

    nombre_empresa = empresa_sel or 'todas'
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="asistencia_remota_{nombre_empresa}_{fecha_inicio}_{fecha_fin}.csv"'

    writer = csv.writer(response)
    writer.writerow(['reloj', 'gafete', 'mes', 'dia', 'hora'])
    for check in checks:
        checked_at_local = timezone.localtime(check.checked_at)
        numero = check.employee.employee_number
        writer.writerow([
            numero,
            numero,
            checked_at_local.strftime('%m'),
            checked_at_local.strftime('%d'),
            checked_at_local.strftime('%H:%M:%S'),
        ])

    return response
