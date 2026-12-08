class TotalcheckRouter:
    """Bloquea cualquier migración contra la BD externa 'totalcheck'.

    Esa base es del sistema de checador físico (Totalcheck); aquí solo se lee
    (tc_locations/tc_stations) para las geocercas de Asistencia remota, nunca
    se debe crear ni modificar su esquema desde HRMS.
    """

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == 'totalcheck':
            return False
        return None
