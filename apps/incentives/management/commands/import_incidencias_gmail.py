"""
Management command para importar incidencias/correcciones de corte desde Gmail.

Uso:
  # Importar el Excel más reciente (todas las semanas nuevas)
  python manage.py import_incidencias_gmail

  # Importar solo una semana específica del Excel
  python manage.py import_incidencias_gmail --semana 2026-09-27

  # Forzar sobreescritura de semanas que ya existen
  python manage.py import_incidencias_gmail --forzar

  # Solo importar semanas a partir de cierta fecha (útil la primera vez)
  python manage.py import_incidencias_gmail --desde 2026-09-01

  # Usar remitente alternativo
  python manage.py import_incidencias_gmail --remitente otro@totalgas.com
"""

from datetime import date
from django.core.management.base import BaseCommand

from apps.incentives.gmail_incidencias_service import importar_y_guardar_incidencias


class Command(BaseCommand):
    help = 'Importa incidencias/correcciones de corte desde el Excel adjunto en Gmail'

    def add_arguments(self, parser):
        parser.add_argument(
            '--semana',
            type=str,
            default=None,
            help='Semana a importar en formato YYYY-MM-DD (por defecto: la del correo más reciente)',
        )
        parser.add_argument(
            '--forzar',
            action='store_true',
            default=False,
            help='Sobreescribir semanas que ya existen en la base de datos',
        )
        parser.add_argument(
            '--desde',
            type=str,
            default=None,
            help='Solo importar semanas a partir de esta fecha YYYY-MM-DD (útil la primera vez)',
        )
        parser.add_argument(
            '--remitente',
            type=str,
            default=None,
            help='Correo del remitente alternativo',
        )

    def handle(self, *args, **options):
        semana_filtro = None
        if options['semana']:
            try:
                semana_filtro = date.fromisoformat(options['semana'])
            except ValueError:
                self.stderr.write(self.style.ERROR(
                    'Formato de semana inválido. Usa YYYY-MM-DD (ej. 2026-09-27)'
                ))
                return

        desde_filtro = None
        if options['desde']:
            try:
                desde_filtro = date.fromisoformat(options['desde'])
            except ValueError:
                self.stderr.write(self.style.ERROR(
                    'Formato de --desde inválido. Usa YYYY-MM-DD (ej. 2026-09-01)'
                ))
                return

        self.stdout.write('Buscando correo de incidencias en Gmail...')

        resultado = importar_y_guardar_incidencias(
            remitente=options.get('remitente'),
            forzar=options['forzar'],
            semana_filtro=semana_filtro,
            desde_filtro=desde_filtro,
        )

        if resultado['error']:
            self.stderr.write(self.style.ERROR(f'Error: {resultado["error"]}'))
            return

        self.stdout.write(f'Correo encontrado (msg_id: {resultado["msg_id"]}).')

        for item in resultado['semanas']:
            if item['omitida']:
                self.stdout.write(self.style.WARNING(
                    f'  Semana {item["semana"]} ya importada — omitiendo '
                    f'(usa --forzar para sobreescribir)'
                ))
            else:
                self.stdout.write(self.style.SUCCESS(
                    f'  Semana {item["semana"]}: {item["guardados"]} registros guardados'
                    + (f', {item["sin_match"]} sin match de estación' if item['sin_match'] else '')
                ))

        self.stdout.write(self.style.SUCCESS(
            f'\nTotal importado: {resultado["total_guardados"]} registros'
            + (f', {resultado["total_sin_match"]} sin match' if resultado['total_sin_match'] else '')
        ))
