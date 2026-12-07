from django.db import migrations

# Snapshot de BAJIO_TEAM_KEYS (apps/incentives/constants.py) al momento de esta migración.
# Se copia aquí en vez de importarse para que la migración no dependa de código de otra app.
BAJIO_TEAM_KEYS = {
    '11007', '1376', '12900', 'Picachos', 'Ventanas', 'San Rafael',
    'Puertecito', 'Jesus Maria', 'Gabriela Mistral', 'Colosio',
}


def set_es_bajio(apps, schema_editor):
    Station = apps.get_model('stations', 'Station')
    Station.objects.filter(team_key__in=BAJIO_TEAM_KEYS).update(es_bajio=True)
    Station.objects.exclude(team_key__in=BAJIO_TEAM_KEYS).update(es_bajio=False)


def unset_es_bajio(apps, schema_editor):
    Station = apps.get_model('stations', 'Station')
    Station.objects.update(es_bajio=False)


class Migration(migrations.Migration):

    dependencies = [
        ('stations', '0003_station_es_bajio'),
    ]

    operations = [
        migrations.RunPython(set_es_bajio, unset_es_bajio),
    ]
