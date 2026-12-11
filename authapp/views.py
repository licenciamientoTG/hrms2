from datetime import date, timedelta

from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.contrib.auth import get_user_model

from .forms import LoginForm, RegisterForm
from apps.courses.models import EnrolledCourse, CourseHeader, CourseAssignment
from apps.employee.models import Employee
from apps.recognitions.models import Recognition


def login_view(request):
    next_url = request.POST.get('next') or request.GET.get('next')

    if request.method == "POST":
        form = LoginForm(data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            
            if next_url:
                return redirect(next_url) 
            else:
                return redirect("home")    
    else:
        form = LoginForm()

    return render(request, "authapp/login.html", {"form": form})


@login_required
def register_view(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("home")
        else:
            messages.error(request, "Error al registrar usuario")
    else:
        form = RegisterForm()

    return render(request, "authapp/register.html", {"form": form})


@login_required
def logout_view(request):
    logout(request)
    return redirect("login")


# ==========================
#  Helper para 3er lunes de noviembre
# ==========================

def third_monday_of_november(year: int) -> date:
    """
    Regresa la fecha del tercer lunes de noviembre del año dado.
    """
    nov1 = date(year, 11, 1)
    # weekday(): lunes = 0 ... domingo = 6
    offset = (0 - nov1.weekday()) % 7  # 0 = lunes
    first_monday = nov1 + timedelta(days=offset)
    third_monday = first_monday + timedelta(weeks=2)  # 3er lunes
    return third_monday


# ==========================
#  Home / Dashboard de usuario
# ==========================

def _proximos_cumpleanieros(today, dias=30, limite=5):
    """
    Regresa los próximos empleados activos a cumplir años dentro de la
    ventana de días indicada, ordenados del más próximo al más lejano.
    """
    candidatos = Employee.objects.filter(
        is_active=True,
        birth_date__isnull=False,
    ).select_related("job_position", "station", "department").only(
        "id", "first_name", "last_name", "birth_date",
        "job_position__title", "station__name", "department__name",
    )

    proximos = []
    for emp in candidatos:
        try:
            siguiente = emp.birth_date.replace(year=today.year)
        except ValueError:
            # 29 de febrero en año no bisiesto
            siguiente = emp.birth_date.replace(year=today.year, day=28)

        if siguiente < today:
            try:
                siguiente = siguiente.replace(year=today.year + 1)
            except ValueError:
                siguiente = siguiente.replace(year=today.year + 1, day=28)

        faltan = (siguiente - today).days
        if 0 <= faltan <= dias:
            lugar = emp.station.name if emp.station else (
                emp.department.name if emp.department else ""
            )
            proximos.append({
                "nombre": f"{emp.first_name} {emp.last_name}".strip(),
                "puesto": emp.job_position.title if emp.job_position else "",
                "lugar": lugar,
                "fecha": siguiente,
                "faltan": faltan,
            })

    proximos.sort(key=lambda p: p["faltan"])

    # Un mismo empleado puede tener registros activos en más de una
    # empresa; no mostrar su cumpleaños repetido en la lista.
    vistos = set()
    sin_duplicados = []
    for p in proximos:
        clave = (p["nombre"], p["fecha"])
        if clave not in vistos:
            vistos.add(clave)
            sin_duplicados.append(p)

    return sin_duplicados[:limite]


@login_required
def home(request):
    # --- Dashboard de superusuario ---
    if request.user.is_staff:
        User = get_user_model()
        total_colaboradores = User.objects.filter(
            is_active=True,
            is_superuser=False,
        ).count()

        ultimo_comunicado = Recognition.objects.filter(
            status="published"
        ).order_by("-published_at").first()

        proximos_cumpleanieros = _proximos_cumpleanieros(timezone.localdate())

        return render(request, "authapp/home.html", {
            "total_colaboradores": total_colaboradores,
            "ultimo_comunicado": ultimo_comunicado,
            "proximos_cumpleanieros": proximos_cumpleanieros,
        })

    # --- Dashboard de usuario normal ---
    user = request.user
    today = timezone.localdate()
    is_birthday = False


    try:
        empleado = Employee.objects.get(user=user)
        vacation_balance = empleado.vacation_balance or 0
        saving_fund = empleado.saving_fund or 0

        # ==== Lógica de Cumpleaños desde CURP ====
        if empleado.curp and len(empleado.curp) >= 10:
            try:
                # CURP: XXXXYYMMDD... 
                # Ejemplo: GOMR920514 -> Mes: 05, Día: 14
                mes_curp = int(empleado.curp[6:8])
                dia_curp = int(empleado.curp[8:10])
                
                if today.month == mes_curp and today.day == dia_curp:
                    is_birthday = True
            except (ValueError, IndexError):
                # Si la CURP no tiene números en esas posiciones, ignoramos
                pass

    except Employee.DoesNotExist:
        vacation_balance = 0
        saving_fund = 0

    # ==== Avance entre 3ª semana de noviembre pasada y próxima ====
    current_year_target = third_monday_of_november(today.year)

    if today >= current_year_target:
        last_saving_date = current_year_target
        next_saving_date = third_monday_of_november(today.year + 1)
    else:
        last_saving_date = third_monday_of_november(today.year - 1)
        next_saving_date = current_year_target

    total_days = (next_saving_date - last_saving_date).days or 1
    elapsed_days = max((today - last_saving_date).days, 0)

    saving_progress_percent = int(elapsed_days * 100 / total_days)
    saving_progress_percent = max(0, min(saving_progress_percent, 100))

    # ==== Cursos ====
    enrolled_courses = EnrolledCourse.objects.filter(
        user=user
    ).select_related('course', 'course__config')
    assigned_courses = [e.course for e in enrolled_courses]

    public_courses = CourseHeader.objects.filter(config__audience="all_users")

    assigned_by_type = CourseAssignment.objects.filter(
        assignment_type="all_users"
    ).values_list("course_id", flat=True)
    type_based_courses = CourseHeader.objects.filter(id__in=assigned_by_type)

    all_courses = list(set(assigned_courses) | set(public_courses) | set(type_based_courses))

    for course in all_courses:
        if hasattr(course, 'config') and course.config and course.config.deadline is not None:
            deadline_date = course.created_at + timedelta(days=course.config.deadline)
            course.deadline_date = deadline_date.date()
        else:
            course.deadline_date = None

    in_progress_courses_count = sum(
        1 for c in all_courses if c.deadline_date is None or c.deadline_date > today
    )

    return render(request, "authapp/home_user.html", {
        "in_progress_courses_count": in_progress_courses_count,
        "vacation_balance": vacation_balance,
        "saving_fund": saving_fund,
        "saving_progress_percent": saving_progress_percent,
        "next_saving_date": next_saving_date,
        "last_saving_date": last_saving_date,
        "is_birthday": is_birthday,
    })

PUESTOS_CHECADOR = {
    "Gerente De Estación",
    "Subgerente De Estacion",
    "Oficial de Servicio al Cliente",
    "Jefe de Zona bajio",
    "Jefe de Zona Operaciones",
    "Gerente De Operaciones",
    "Auxiliar De Nomina",
    "Supervisor De Nóminas",
    "Supervisor de Relaciones Laborales",
    "Gerente De Capital Humano",
}


def usuario_requiere_checador(user):
    """Retorna True si el puesto del usuario está en la lista de puestos que deben firmar."""
    try:
        return user.employee.job_position.title in PUESTOS_CHECADOR
    except Exception:
        return False


@login_required
def checador_policy_view(request):
    if request.method == "POST":
        from .models import UserProfile
        from django.utils import timezone

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.accepted_checador_policy = True
        if not profile.accepted_checador_policy_at:
            profile.accepted_checador_policy_at = timezone.now()
        profile.last_checador_policy_at = timezone.now()
        profile.save()
        return redirect("home")

    return render(request, "authapp/checador_policy.html")


@login_required
def terms_and_conditions_view(request):
    if request.method == "POST":
        from .models import UserProfile 
        
        profile, created = UserProfile.objects.get_or_create(user=request.user)
        

        if created:
            if request.user.is_staff or request.user.is_superuser:
                profile.must_change_password = False
            else:
                # Si quieres que a los empleados normales SI les pida cambio 
                # la primera vez, deja esto en True. 
                # Si prefieres que NADIE repita el proceso, ponlo en False.
                profile.must_change_password = False 

        # 3. Guardamos la aceptación de términos
        profile.accepted_terms = True
        profile.save()
        
        return redirect("home")
    
    return render(request, "authapp/terms_and_conditions.html")
