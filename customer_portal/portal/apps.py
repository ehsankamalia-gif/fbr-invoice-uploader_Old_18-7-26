import os
import sys

from django.apps import AppConfig


class PortalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'portal'

    def ready(self):
        # Skip management commands. Start scheduled backups in the live
        # runserver child and in Waitress, which is how the portal is served.
        skip = {
            'migrate', 'makemigrations', 'collectstatic', 'shell', 'test',
            'createsuperuser', 'check', 'showmigrations', 'dbshell',
        }
        if any(cmd in sys.argv for cmd in skip):
            return
        if (
            'runserver' in sys.argv
            and os.environ.get('RUN_MAIN') != 'true'
            and '--noreload' not in sys.argv
        ):
            return
        try:
            from .backup_portal_service import start_scheduler_if_enabled
            start_scheduler_if_enabled()
        except Exception:
            pass
