#!/bin/bash
# Prepares the platform on PythonAnywhere. Safe to run again after an update.
# Create the web app first (Web tab, Manual configuration, Python 3.12 or newer).
set -e
cd "$(dirname "$0")/.."
PROJECT="$(pwd)"
HOST="$(echo "$USER" | tr '[:upper:]' '[:lower:]').${PYTHONANYWHERE_DOMAIN:-pythonanywhere.com}"
WSGI="/var/www/$(echo "$HOST" | tr '.' '_')_wsgi.py"

if [ ! -f "$WSGI" ]; then
    echo "Web app not found. Create it on the Web tab first, then run this script again."
    exit 1
fi

# Use the same Python version as the web app.
PY="${1:-python3.13}"
[ -d venv ] || "$PY" -m venv venv
venv/bin/pip install --no-cache-dir -q -r requirements.txt

if [ ! -f .env ]; then
    venv/bin/python - "$HOST" <<'PY' > .env
import secrets, sys
print("DJANGO_SECRET_KEY=" + secrets.token_urlsafe(50))
print("DJANGO_DEBUG=0")
print("DJANGO_ALLOWED_HOSTS=" + sys.argv[1])
print("DEMO_ADMIN_PASSWORD=" + secrets.token_urlsafe(12))
print("DEMO_RESIDENT_PASSWORD=" + secrets.token_urlsafe(9))
PY
    chmod 600 .env
fi

mkdir -p media
venv/bin/python manage.py migrate --noinput
venv/bin/python manage.py seed_demo
venv/bin/python manage.py collectstatic --noinput

cat > "$WSGI" <<PY
import os
import sys

sys.path.insert(0, "$PROJECT")
os.environ["DJANGO_SETTINGS_MODULE"] = "upm_platform.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
PY

echo
echo "Done. Now fill in the Web tab:"
echo "  Virtualenv:            $PROJECT/venv"
echo "  Static files /static/  $PROJECT/staticfiles"
echo "  Static files /media/   $PROJECT/media"
echo "  Force HTTPS:           Enabled"
echo "Then click Reload and open https://$HOST"
echo "The passwords for admin, ali, and siti are in $PROJECT/.env"
