"""Gunicorn config for GradientM Talent Platform.

Socket.IO in voiceagent requires eventlet (or gevent) and a single worker
unless a Redis message queue is configured. We default to -w 1 for safety.
Set SOCKETIO_MESSAGE_QUEUE in env and bump `workers` if you attach Redis.
"""
import os
import multiprocessing

bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"
worker_class = os.getenv("GUNICORN_WORKER_CLASS", "eventlet")

# Socket.IO constraint: stick to 1 worker unless Redis queue is enabled.
if os.getenv("SOCKETIO_MESSAGE_QUEUE"):
    workers = int(os.getenv("GUNICORN_WORKERS", str(multiprocessing.cpu_count() * 2 + 1)))
else:
    workers = 1

threads = int(os.getenv("GUNICORN_THREADS", "1"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))

accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOGLEVEL", "info")
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(L)s "%(f)s" "%(a)s"'

preload_app = False  # sub-apps are imported at module load; safe either way,
                     # but preload=False keeps eventlet happy.
