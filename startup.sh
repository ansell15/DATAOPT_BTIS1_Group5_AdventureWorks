#!/bin/sh
# Startup command for the published site (Azure App Service runs this from the app folder).
set -e
DB="${DJANGO_DB_PATH:-db.sqlite3}"
mkdir -p "$(dirname "$DB")"
FIRST_BOOT=0; [ -f "$DB" ] || FIRST_BOOT=1
python manage.py migrate --noinput
# Demo roles, users and targets only on the first boot, so later changes made on the site survive restarts.
if [ "$FIRST_BOOT" = 1 ]; then python manage.py seed_roles; fi
exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 600 awreports.wsgi
