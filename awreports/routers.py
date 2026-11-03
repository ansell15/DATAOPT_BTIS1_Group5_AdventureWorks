class AdventureWorksRouter:
    """Django's own tables (users, roles, app data) live in 'default'.
    AdventureWorks is only ever read with raw SQL, so nothing may migrate there."""

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        return db == "default"
