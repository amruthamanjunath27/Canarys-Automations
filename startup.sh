#!/usr/bin/env bash
set -euo pipefail

# GradientM Talent Platform — Azure App Service / container startup.
# Linux only (Socket.IO's eventlet worker doesn't run on Windows App Service).

export PYTHONUNBUFFERED=1

# If dependencies aren't baked into the image, install them on first boot.
if [[ -f requirements.txt && "${SKIP_PIP_INSTALL:-}" != "1" ]]; then
    python -m pip install --no-cache-dir -r requirements.txt
fi

exec gunicorn -c gunicorn.conf.py wsgi:application
