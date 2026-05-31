"""WSGI entrypoint for gunicorn.

Run in production:
    gunicorn -c gunicorn.conf.py wsgi:application
"""
from app import application  # noqa: F401
