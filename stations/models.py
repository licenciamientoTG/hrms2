from django.db import models


class Station(models.Model):
    numero_estacion = models.CharField(max_length=20, blank=True, verbose_name='N° de estación')
    team_key = models.CharField(max_length=50, unique=True, verbose_name='Clave interna')
    nombre = models.CharField(max_length=100, verbose_name='Nombre')
    zona = models.CharField(max_length=20, blank=True, verbose_name='Zona')
    jefe_zona = models.CharField(max_length=100, blank=True, verbose_name='Jefe de zona')
    responsable = models.CharField(max_length=100, blank=True, verbose_name='Responsable')
    razon_social = models.CharField(max_length=150, blank=True, verbose_name='Razón social')

    class Meta:
        verbose_name = 'Estación'
        verbose_name_plural = 'Estaciones'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.team_key} — {self.nombre}"
