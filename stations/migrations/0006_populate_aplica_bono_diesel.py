from django.db import migrations

# Snapshot de DIESEL_TEAM_KEYS (apps/incentives/constants.py) al momento de esta migración.
# No es "¿vende diésel?": Parral (2172) y Puerto de Palos (6947) sí venden diésel
# pero usan Categoría A (sin indicador de Venta Diésel) y quedan fuera a propósito.
DIESEL_TEAM_KEYS = {
    '1376', '4179', '4188', '5465', '8244', '9191', '9235', '9893',
    'Ejercito', 'Satelite', 'Fuentes', 'Clara', 'Solis', 'Santiago',
    'Jarudo', 'Villahumada', 'Travel Center', 'Picachos', 'San Rafael',
    'Praxedis',
}


def set_aplica_bono_diesel(apps, schema_editor):
    Station = apps.get_model('stations', 'Station')
    Station.objects.filter(team_key__in=DIESEL_TEAM_KEYS).update(aplica_bono_diesel=True)
    Station.objects.exclude(team_key__in=DIESEL_TEAM_KEYS).update(aplica_bono_diesel=False)


def unset_aplica_bono_diesel(apps, schema_editor):
    Station = apps.get_model('stations', 'Station')
    Station.objects.update(aplica_bono_diesel=False)


class Migration(migrations.Migration):

    dependencies = [
        ('stations', '0005_station_aplica_bono_diesel'),
    ]

    operations = [
        migrations.RunPython(set_aplica_bono_diesel, unset_aplica_bono_diesel),
    ]
