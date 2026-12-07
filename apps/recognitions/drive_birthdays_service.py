"""
Sincroniza comunicados de cumpleaños (categoría CUMPLEAÑOS) contra la carpeta
de Google Drive donde la compañera de RH deja las fotos de los cumpleañeros.

Estructura esperada en Drive (carpeta raíz ROOT_FOLDER_ID):
  <año>/<MES EN MAYÚSCULAS>/
      <YYYY-MM-DD>_<Nombre_Completo>.png
      Cumpleanos_<Mes>_<Año>.xlsx   (opcional, formato nuevo desde 2027)
        columnas: Número de empleado | Nombre completo | Puesto
                  | Fecha de cumpleaños | Columna 1 (si dice "AquaCar..." → grupo Aquacar) | Observaciones

El Excel es la fuente más confiable (número de empleado exacto + bandera de
AquaCar). Si una foto no tiene fila correspondiente en el Excel del mes (o el
mes no trae Excel), se cae a emparejar por nombre + fecha de nacimiento.

Se dispara manualmente desde el botón "Actualizar cumpleaños" en
recognition_list_admin.html (no corre por cron).
"""
import io
import os
import re
import logging
import unicodedata
from datetime import date, datetime, time, timedelta

import openpyxl
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from apps.employee.models import Employee
from .models import Recognition, RecognitionCategory, RecognitionMedia

logger = logging.getLogger(__name__)

ROOT_FOLDER_ID = '1L0GE5Vy6hwyUY0voXw4VJE0Vt2WoSDku'
GROUP_AQUACAR = 'Aquacar'
GROUP_DEFAULT = 'Corporativo'
PUBLISH_HOUR_LOCAL = 8

_CREDS_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', 'credentials', 'hrms-incentivos-90f7092e0790.json'
)
_SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

FOLDER_MIME = 'application/vnd.google-apps.folder'
FILENAME_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})_(.+)\.(png|jpe?g)$', re.IGNORECASE)


def _get_drive_service():
    creds_path = os.path.abspath(_CREDS_PATH)
    creds = service_account.Credentials.from_service_account_file(creds_path, scopes=_SCOPES)
    return build('drive', 'v3', credentials=creds, cache_discovery=False)


def _normalize(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode('ascii')
    return s.upper().strip()


def _name_tokens(s):
    return set(_normalize((s or '').replace(',', ' ')).split())


def _shift_weekend(d):
    """Si cae sábado/domingo, el comunicado se publica el viernes anterior."""
    if d.weekday() == 5:   # sábado
        return d - timedelta(days=1)
    if d.weekday() == 6:   # domingo
        return d - timedelta(days=2)
    return d


def _list_children(service, folder_id):
    out, page_token = [], None
    while True:
        resp = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            fields='nextPageToken, files(id, name, mimeType)',
            pageToken=page_token,
        ).execute()
        out.extend(resp.get('files', []))
        page_token = resp.get('nextPageToken')
        if not page_token:
            break
    return out


def _walk_month_folders(service, folder_id):
    """Regresa las carpetas 'hoja' (las que contienen imágenes/excel), recorriendo recursivamente."""
    children = _list_children(service, folder_id)
    subfolders = [c for c in children if c['mimeType'] == FOLDER_MIME]
    if not subfolders:
        return [(folder_id, children)]
    leaves = []
    for sf in subfolders:
        leaves.extend(_walk_month_folders(service, sf['id']))
    return leaves


def _download_file(service, file_id):
    return service.files().get_media(fileId=file_id).execute()


def _parse_month_excel(service, excel_file):
    try:
        data = _download_file(service, excel_file['id'])
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:
        logger.warning('No se pudo leer %s: %s', excel_file['name'], exc)
        return []

    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    header = [(h or '').strip() for h in rows[0]]
    if 'Número de empleado' not in header or 'Fecha de cumpleaños' not in header:
        return []  # formato viejo/distinto, no lo soportamos: cae a fallback por nombre

    out = []
    for row in rows[1:]:
        if not any(c is not None for c in row):
            continue
        out.append(dict(zip(header, row)))
    return out


def _index_excel_rows_by_date(rows):
    by_date = {}
    for row in rows:
        fecha = row.get('Fecha de cumpleaños')
        if not fecha:
            continue
        d = fecha.date() if hasattr(fecha, 'date') else fecha
        shifted = _shift_weekend(d)
        by_date.setdefault(d, []).append(row)
        if shifted != d:
            by_date.setdefault(shifted, []).append(row)
    return by_date


def _find_excel_row(by_date, img_date, img_tokens):
    candidates = by_date.get(img_date, [])
    if len(candidates) == 1:
        return candidates[0]
    for row in candidates:
        rtoks = _name_tokens(row.get('Nombre completo'))
        if img_tokens <= rtoks or rtoks <= img_tokens:
            return row
    return None


def _is_aqua(row):
    valor = _normalize(str(row.get('Columna 1') or ''))
    return 'AQUA' in valor


def _employee_by_number(numero_empleado, name_tokens):
    numero = numero_empleado
    if isinstance(numero, float):
        numero = int(numero)
    numero_str = str(numero).strip()

    candidates = list(Employee.objects.filter(employee_number=numero_str))
    if not candidates:
        return None, 'número de empleado del Excel no existe en el sistema'

    pool = [c for c in candidates if c.is_active] or candidates
    if len(pool) == 1:
        return (pool[0] if pool[0].is_active else None), (
            None if pool[0].is_active else 'el empleado encontrado ya no está activo'
        )

    for c in pool:
        etoks = _name_tokens(f'{c.first_name} {c.last_name}')
        if name_tokens <= etoks or etoks <= name_tokens:
            return (c if c.is_active else None), (
                None if c.is_active else 'el empleado encontrado ya no está activo'
            )
    return None, 'número de empleado ambiguo entre varias empresas y no se pudo desambiguar por nombre'


def _match_by_name_and_birthdate(full_name, file_date):
    """Fallback cuando no hay fila de Excel: nombre del archivo + fecha de nacimiento."""
    tokens = _name_tokens(full_name)
    if not tokens:
        return None, 'nombre vacío en el archivo', None

    name_candidates = []
    for emp in Employee.objects.exclude(birth_date__isnull=True):
        etoks = _name_tokens(f'{emp.first_name} {emp.last_name}')
        if tokens <= etoks or etoks <= tokens:
            name_candidates.append(emp)

    if not name_candidates:
        return None, 'empleado no encontrado por nombre', None

    valid = []
    for emp in name_candidates:
        try:
            real_bday = date(file_date.year, emp.birth_date.month, emp.birth_date.day)
        except ValueError:
            continue
        shifted = _shift_weekend(real_bday)
        if file_date == real_bday or file_date == shifted:
            valid.append((emp, shifted))

    if not valid:
        return None, 'la fecha del archivo no coincide con el nacimiento de ningún empleado con ese nombre', None

    active_valid = [pair for pair in valid if pair[0].is_active]
    if not active_valid:
        return None, 'el empleado encontrado ya no está activo', None
    if len(active_valid) > 1:
        return None, 'coincidencia ambigua: varios empleados activos con ese nombre y fecha', None

    emp, publish_date = active_valid[0]
    return emp, None, publish_date


def sync_birthday_recognitions(actor_user):
    """
    Crea/elimina comunicados de cumpleaños comparando el estado actual de la
    carpeta de Drive contra los comunicados 'scheduled' de categoría CUMPLEAÑOS.

    Retorna: {'created': [...], 'skipped': [...], 'removed': [...], 'error': str|None}
    """
    category = RecognitionCategory.objects.filter(title__iexact='CUMPLEAÑOS').first()
    if category is None:
        return {'created': [], 'skipped': [], 'removed': [], 'error': 'No existe la categoría CUMPLEAÑOS.'}

    try:
        service = _get_drive_service()
        leaf_folders = _walk_month_folders(service, ROOT_FOLDER_ID)
    except HttpError as exc:
        logger.error('Error leyendo Drive para sync de cumpleaños: %s', exc, exc_info=True)
        return {'created': [], 'skipped': [], 'removed': [], 'error': f'No se pudo leer Google Drive: {exc}'}

    created, skipped = [], []
    found_pairs = set()          # (employee_id, year) con foto válida en Drive
    years_with_drive_data = set()

    for _folder_id, children in leaf_folders:
        images = [c for c in children if FILENAME_RE.match(c['name'])]
        if not images:
            continue

        excel_files = [c for c in children if c['name'].lower().endswith('.xlsx')]
        excel_rows = _parse_month_excel(service, excel_files[0]) if excel_files else []
        rows_by_date = _index_excel_rows_by_date(excel_rows)

        for f in images:
            m = FILENAME_RE.match(f['name'])
            y, mo, da, raw_name, _ext = m.groups()
            try:
                file_date = date(int(y), int(mo), int(da))
            except ValueError:
                skipped.append((f['name'], 'fecha inválida en el nombre del archivo'))
                continue

            years_with_drive_data.add(file_date.year)
            full_name = raw_name.replace('_', ' ')
            img_tokens = _name_tokens(full_name)

            row = _find_excel_row(rows_by_date, file_date, img_tokens)
            is_aqua = False

            if row is not None:
                employee, reason = _employee_by_number(row.get('Número de empleado'), img_tokens)
                if employee is None:
                    skipped.append((f['name'], reason))
                    continue
                publish_date = _shift_weekend(row['Fecha de cumpleaños'].date())
                is_aqua = _is_aqua(row)
            else:
                employee, reason, publish_date = _match_by_name_and_birthdate(full_name, file_date)
                if employee is None:
                    skipped.append((f['name'], reason))
                    continue

            found_pairs.add((employee.id, file_date.year))

            if publish_date < timezone.localdate():
                skipped.append((f['name'], 'fecha ya pasada, no se crea un comunicado retroactivo'))
                continue

            if not employee.user_id:
                skipped.append((f['name'], 'el empleado no tiene usuario vinculado en el sistema'))
                continue

            ya_existe = Recognition.objects.filter(
                category=category, recipients=employee.user, publish_at__year=file_date.year
            ).exists()
            if ya_existe:
                continue

            try:
                content = _download_file(service, f['id'])
            except HttpError as exc:
                skipped.append((f['name'], f'no se pudo descargar la imagen: {exc}'))
                continue

            publish_at = timezone.make_aware(
                datetime.combine(publish_date, time(PUBLISH_HOUR_LOCAL, 0)),
                timezone.get_current_timezone(),
            )

            grupo = Group.objects.filter(name=GROUP_AQUACAR if is_aqua else GROUP_DEFAULT).first()

            with transaction.atomic():
                rec = Recognition.objects.create(
                    author=actor_user,
                    category=category,
                    email_subject=f"¡¡FELIZ CUMPLEAÑOS!! {full_name.upper()}",
                    publish_at=publish_at,
                    notify_email=True,
                    notify_push=True,
                    status='scheduled',
                    is_public=False,
                    cumpleanos_numero_empleado=employee.employee_number,
                    cumpleanos_nombre=full_name,
                )
                if grupo:
                    rec.target_groups.set([grupo])
                rec.recipients.add(employee.user)
                RecognitionMedia.objects.create(recognition=rec, file=ContentFile(content, name=f['name']))

            created.append((f['name'], f'{employee.first_name} {employee.last_name}', publish_date))

    # --- Limpieza: comunicados programados que ya no deben existir ---
    # Se vuelve a buscar al empleado por número de reloj + nombre (igual que
    # al crearlo), no vía 'recipients' (se vacía solo al dar de baja). Un
    # comunicado sin estos datos guardados (p.ej. creado a mano) NO se toca.
    removed = []
    qs = Recognition.objects.filter(category=category, status='scheduled')
    for rec in qs:
        year = rec.publish_at.year if rec.publish_at else None
        if year not in years_with_drive_data:
            continue  # no tenemos info confiable de Drive para ese año, no tocar

        numero = rec.cumpleanos_numero_empleado
        if not numero:
            continue  # sin número guardado, no podemos resolver a quién pertenece

        emp, _reason = _employee_by_number(numero, _name_tokens(rec.cumpleanos_nombre or ''))
        sin_usuario_activo = not (emp and emp.user_id and emp.user.is_active)
        if not emp or sin_usuario_activo:
            motivo = 'empleado inactivo' if not emp else 'empleado sin usuario activo'
            removed.append((rec.id, rec.cumpleanos_nombre or '(sin nombre)', motivo))
            rec.status = 'draft'
            rec.publish_at = None
            rec.save(update_fields=['status', 'publish_at'])
            continue

        foto_eliminada = (emp.id, year) not in found_pairs
        if foto_eliminada:
            removed.append((rec.id, f'{emp.first_name} {emp.last_name}', 'foto eliminada de Drive'))
            rec.delete()

    return {'created': created, 'skipped': skipped, 'removed': removed, 'error': None}
