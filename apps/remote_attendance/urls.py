from django.urls import path

from .views import (
    exportar_checadas_excel,
    registrar_checada,
    remote_attendance_dashboard,
    remote_attendance_dashboard_admin,
    remote_attendance_dashboard_user,
)

urlpatterns = [
    path('', remote_attendance_dashboard, name='remote_attendance_dashboard'),
    path('user/', remote_attendance_dashboard_user, name='remote_attendance_dashboard_user'),
    path('admin/', remote_attendance_dashboard_admin, name='remote_attendance_dashboard_admin'),
    path('checar/', registrar_checada, name='registrar_checada'),
    path('exportar/', exportar_checadas_excel, name='exportar_checadas_excel'),
]
