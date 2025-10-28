# api/apps.py
from django.apps import AppConfig
from django.conf import settings
from django.core.management import call_command
import psycopg
from threading import Thread

class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'

    def ready(self):
        # Run DB creation and migrations in a separate thread
        Thread(target=self.ensure_db_and_migrations).start()

    def ensure_db_and_migrations(self):
        db_settings = settings.DATABASES["default"]
        dbname = db_settings["NAME"]
        user = db_settings["USER"]
        password = db_settings["PASSWORD"]
        host = db_settings.get("HOST", "localhost")
        port = db_settings.get("PORT", 5432)

        # 1️⃣ Ensure database exists
        try:
            with psycopg.connect(dbname="postgres", user=user, password=password, host=host, port=port) as conn:
                conn.autocommit = True
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
                    if not cur.fetchone():
                        cur.execute(f'CREATE DATABASE "{dbname}"')
                        print(f"✅ Database {dbname} created.")
        except Exception as e:
            print(f"⚠️ Could not ensure database exists: {e}")
            return

        # 2️⃣ Run migrations safely in a separate thread
        try:
            call_command("makemigrations", interactive=False, verbosity=1)
            call_command("migrate", interactive=False, verbosity=1)
            print("✅ Migrations applied.")
        except Exception as e:
            print(f"⚠️ Migration error: {e}")
