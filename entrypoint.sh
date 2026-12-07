#!/bin/sh
# Runs on every container start: update the database, load the food
# catalogue (safe to repeat), then start the web server.
set -e
python manage.py migrate --noinput
python manage.py load_foods
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-2}" --threads "${GUNICORN_THREADS:-1}" --timeout 60
