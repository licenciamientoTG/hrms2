import json
from collections import defaultdict
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.employee.models import Employee

from .models import CheckLocation, RemoteCheck
from .services import estado_checada, horas_trabajadas_semana, match_location

PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA = {
    'Oficial de Servicio al Cliente',
    'Gerente De Estación',
    'Subgerente De Estacion',
}


def _employee_requerido(request):
    return get_object_or_404(Employee, user=request.user)


def _puede_checar(employee):
    return not (employee.job_position and employee.job_position.title in PUESTOS_EXCLUIDOS_ASISTENCIA_REMOTA)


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

    if not request.user.has_perm('remote_attendance.Modulo_asistencia_remota'):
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

    if not request.user.has_perm('remote_attendance.Modulo_asistencia_remota'):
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
    fecha_inicio = request.GET.get('fecha_inicio') or str(timezone.localdate() - timedelta(days=7))
    fecha_fin = request.GET.get('fecha_fin') or str(timezone.localdate())

    checks = RemoteCheck.objects.select_related('employee', 'matched_location').filter(
        checked_at__date__gte=fecha_inicio, checked_at__date__lte=fecha_fin,
    )
    if empresa_sel:
        checks = checks.filter(employee__company=empresa_sel)

    checks_recientes = list(checks.order_by('-checked_at')[:500])

    orden_empleados = []
    vistos = set()
    por_empleado = defaultdict(list)
    for c in checks_recientes:
        por_empleado[c.employee_id].append(c)
        if c.employee_id not in vistos:
            vistos.add(c.employee_id)
            orden_empleados.append(c.employee_id)

    checks = []
    for empleado_id in orden_empleados:
        checks.extend(sorted(por_empleado[empleado_id], key=lambda c: c.checked_at, reverse=True))

    checks_json = json.dumps([
        {
            'employee': str(c.employee),
            'lat': float(c.latitude),
            'lng': float(c.longitude),
            'checked_at': timezone.localtime(c.checked_at).strftime('%Y-%m-%d %I:%M %p'),
            'location': c.matched_location.name if c.matched_location else None,
            'distance': c.distance_meters,
            'fuera_de_rango': c.is_out_of_range,
        }
        for c in checks
    ])

    return render(request, 'remote_attendance/admin/dashboard.html', {
        'empresas': empresas,
        'empresa_sel': empresa_sel,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'checks': checks,
        'checks_json': checks_json,
        'geocercas_json': _geocercas_json(),
    })


@login_required
@permission_required('remote_attendance.export_asistencia_remota', raise_exception=True)
def exportar_checadas_excel(request):
    import openpyxl
    from openpyxl.styles import Font

    empresa_sel = request.GET.get('company') or ''
    fecha_inicio = request.GET.get('fecha_inicio') or str(timezone.localdate() - timedelta(days=7))
    fecha_fin = request.GET.get('fecha_fin') or str(timezone.localdate())

    checks = RemoteCheck.objects.select_related('employee', 'matched_location').filter(
        checked_at__date__gte=fecha_inicio, checked_at__date__lte=fecha_fin,
    )
    if empresa_sel:
        checks = checks.filter(employee__company=empresa_sel)
    checks = checks.order_by('employee__last_name', 'checked_at')

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Asistencia remota'

    headers = [
        'Empresa', 'Empleado', 'Número', 'Fecha', 'Hora', 'Semana', 'Año',
        'Ubicación detectada', 'Distancia (m)', 'Fuera de rango', 'Motivo',
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for check in checks:
        checked_at_local = timezone.localtime(check.checked_at)
        ws.append([
            check.employee.company or '',
            str(check.employee),
            check.employee.employee_number,
            checked_at_local.strftime('%Y-%m-%d'),
            checked_at_local.strftime('%I:%M:%S %p'),
            check.week_number,
            check.iso_year,
            check.matched_location.name if check.matched_location else '',
            check.distance_meters or '',
            'Sí' if check.is_out_of_range else 'No',
            check.reason,
        ])

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    nombre_empresa = empresa_sel or 'todas'
    response['Content-Disposition'] = f'attachment; filename="asistencia_remota_{nombre_empresa}_{fecha_inicio}_{fecha_fin}.xlsx"'
    wb.save(response)
    return response
