"""Modelos unmanaged de solo lectura sobre la BD externa 'totalcheck'.

No correr makemigrations sobre estos modelos para crear tablas: el router
TotalcheckRouter bloquea cualquier migración contra esa base. Solo se usan
para leer coordenadas reales de estaciones vía `.using('totalcheck')`.
"""
from django.db import models


class TcLocation(models.Model):
    location_type_id = models.IntegerField()
    name = models.CharField(max_length=191)
    address = models.CharField(max_length=500, null=True, blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    active = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'tc_locations'

    def __str__(self):
        return self.name


class TcStation(models.Model):
    company_id = models.IntegerField(null=True, blank=True)
    zone_id = models.IntegerField(null=True, blank=True)
    location = models.ForeignKey(
        TcLocation, db_column='location_id', on_delete=models.DO_NOTHING, null=True, blank=True,
    )
    code = models.CharField(max_length=50, null=True, blank=True)
    name = models.CharField(max_length=191)
    active = models.BooleanField()

    class Meta:
        managed = False
        db_table = 'tc_stations'

    def __str__(self):
        return self.name
