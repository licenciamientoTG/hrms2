from django.contrib import admin

from .models import CheckLocation, RemoteCheck


@admin.register(CheckLocation)
class CheckLocationAdmin(admin.ModelAdmin):
    list_display = ('name', 'source', 'radius_meters', 'is_active', 'latitude', 'longitude')
    list_filter = ('source', 'is_active')
    search_fields = ('name',)


@admin.register(RemoteCheck)
class RemoteCheckAdmin(admin.ModelAdmin):
    list_display = (
        'employee', 'tipo', 'is_automatic', 'checked_at', 'matched_location', 'is_out_of_range',
        'distance_meters', 'week_number', 'iso_year',
    )
    list_filter = ('tipo', 'is_automatic', 'is_out_of_range', 'matched_location', 'iso_year', 'week_number')
    search_fields = ('employee__first_name', 'employee__last_name', 'employee__employee_number')
    date_hierarchy = 'checked_at'
