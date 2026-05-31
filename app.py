"""GradientM Talent Platform — unified production app (lazy-loaded).

Mounts:
    /            → launcher (home page, loads instantly)
    /ats         → ats2026         (imported on first request)
    /tw          → Talentwiz       (imported on first request)
    /voice       → voiceagent      (imported on first request)
    /socket.io   → Socket.IO       (imported with voiceagent on first use)

Startup does NOT import the sub-apps. Each sub-app is loaded the first time
its URL prefix is hit, then cached for the life of the process. This makes
cold starts ~10x faster (the launcher comes up in <1s) and lets Azure App
Service / container orchestrators mark the container ready before the heavy
Azure SDKs + parser models have loaded.

Production entry points:
    gunicorn -c gunicorn.conf.py wsgi:application
Dev:
    python app.py
"""
from __future__ import annotations

import os
import sys
import contextlib
import logging
import threading
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("launcher")

SUBAPPS = {
    "ats2026":    ROOT / "ats2026",
    "talentwiz":  ROOT / "Talentwiz",
    "voiceagent": ROOT / "voiceagent",
}


# ── Isolation helpers ───────────────────────────────────────────────────────
@contextlib.contextmanager
def _chdir_and_path(directory: Path):
    prev_cwd = os.getcwd()
    dir_str = str(directory)
    inserted = dir_str not in sys.path
    if inserted:
        sys.path.insert(0, dir_str)
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(prev_cwd)
        if inserted:
            try:
                sys.path.remove(dir_str)
            except ValueError:
                pass


def _module_is_from(mod, directory: Path) -> bool:
    f = getattr(mod, "__file__", None)
    if not f:
        return False
    try:
        Path(f).resolve().relative_to(directory.resolve())
        return True
    except (ValueError, OSError):
        return False


def _snapshot_subapp_modules(directory: Path) -> dict:
    return {
        name: mod
        for name, mod in list(sys.modules.items())
        if "." not in name and _module_is_from(mod, directory)
    }


def _purge_dir_modules(directory: Path):
    for name, mod in list(sys.modules.items()):
        if "." not in name and _module_is_from(mod, directory):
            sys.modules.pop(name, None)


_module_snapshots: dict[str, dict] = {}
_module_swap_lock = threading.Lock()


def _import_subapp(key: str, attrs=("app",)):
    import importlib.util
    module_dir = SUBAPPS[key]
    app_file = module_dir / "app.py"
    if not app_file.exists():
        raise FileNotFoundError(f"No app.py in {module_dir}")
    mod_name = f"subapp_{key}"
    spec = importlib.util.spec_from_file_location(mod_name, app_file)
    module = importlib.util.module_from_spec(spec)
    with _chdir_and_path(module_dir):
        for other_key, other_dir in SUBAPPS.items():
            if other_key != key:
                _purge_dir_modules(other_dir)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
    _module_snapshots[key] = _snapshot_subapp_modules(module_dir)
    return tuple(getattr(module, a, None) for a in attrs)


# ── Hardening / middleware ──────────────────────────────────────────────────
def _harden_session(flask_app, cookie_name: str, cookie_path: str):
    flask_app.config["SESSION_COOKIE_NAME"] = cookie_name
    flask_app.config["SESSION_COOKIE_PATH"] = cookie_path
    flask_app.config["SESSION_COOKIE_HTTPONLY"] = True
    flask_app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    flask_app.config["SESSION_COOKIE_SECURE"] = os.getenv("FLASK_ENV", "production") == "production"


class PrefixRedirectFix:
    def __init__(self, app, prefix: str):
        self.app = app
        self.prefix = prefix.rstrip("/")

    def __call__(self, environ, start_response):
        def _start(status, headers, exc_info=None):
            if status.startswith(("301", "302", "303", "307", "308")):
                headers = [
                    (k, self._rewrite(v)) if k.lower() == "location" else (k, v)
                    for k, v in headers
                ]
            return start_response(status, headers, exc_info)
        return self.app(environ, _start)

    def _rewrite(self, location: str) -> str:
        if not location.startswith("/") or location.startswith("//"):
            return location
        if location == self.prefix or location.startswith(self.prefix + "/"):
            return location
        return self.prefix + location


class ModuleScope:
    def __init__(self, app, key: str):
        self.app = app
        self.key = key

    def __call__(self, environ, start_response):
        snap = _module_snapshots.get(self.key, {})
        others = [d for k, d in SUBAPPS.items() if k != self.key]
        with _module_swap_lock:
            for d in others:
                _purge_dir_modules(d)
            for name, mod in snap.items():
                sys.modules[name] = mod
            return self.app(environ, start_response)


class ErrorIsolation:
    def __init__(self, app, tag: str):
        self.app = app
        self.tag = tag
        self.log = logging.getLogger(f"subapp.{tag}")

    def __call__(self, environ, start_response):
        try:
            return self.app(environ, start_response)
        except Exception:
            self.log.exception("Unhandled exception in %s", self.tag)
            start_response("500 Internal Server Error",
                           [("Content-Type", "text/plain; charset=utf-8")])
            return [b"Internal Server Error"]


# ── Lazy sub-app loader ─────────────────────────────────────────────────────
_voice_socketio_ref = {"obj": None}  # populated when voiceagent loads


def _load_voice():
    app, socketio_inst = _import_subapp("voiceagent", attrs=("app", "socketio"))
    _voice_socketio_ref["obj"] = socketio_inst
    return app


def _load_ats():
    (app,) = _import_subapp("ats2026")
    return app


def _load_talentwiz():
    (app,) = _import_subapp("talentwiz")
    return app


_LOADERS = {
    "ats2026":    (_load_ats,       "ats_session",   "/ats"),
    "talentwiz":  (_load_talentwiz, "tw_session",    "/tw"),
    "voiceagent": (_load_voice,     "voice_session", "/voice"),
}


class LazySubApp:
    """WSGI proxy that imports a sub-app on first request, caches the wrapped
    WSGI handler, and forwards all subsequent requests to it.
    """

    def __init__(self, key: str, prefix: str):
        self.key = key
        self.prefix = prefix
        self._wsgi = None
        self._lock = threading.Lock()

    def _build(self):
        loader, cookie_name, cookie_path = _LOADERS[self.key]
        log.info("Lazy-loading %s…", self.key)
        t0 = _now_ms()
        flask_app = loader()
        _harden_session(flask_app, cookie_name, cookie_path)
        wrapped = PrefixRedirectFix(flask_app, self.prefix)
        wrapped = ModuleScope(wrapped, self.key)
        wrapped = ErrorIsolation(wrapped, self.key)
        log.info("  %s ready in %d ms", self.key, _now_ms() - t0)
        return wrapped

    def __call__(self, environ, start_response):
        if self._wsgi is None:
            with self._lock:
                if self._wsgi is None:
                    self._wsgi = self._build()
        return self._wsgi(environ, start_response)


class LazySocketIO:
    """Stands in for the engineio.WSGIApp at /socket.io. On first request it
    triggers voiceagent to load (which registers the socketio instance), then
    delegates. Subsequent requests hit the cached engineio WSGI app."""

    def __init__(self, voice_lazy: "LazySubApp"):
        self.voice_lazy = voice_lazy
        self._wsgi = None
        self._lock = threading.Lock()

    def _build(self):
        # Force voiceagent to load — populates _voice_socketio_ref.
        self.voice_lazy._wsgi or self.voice_lazy._build_sync()
        socketio_inst = _voice_socketio_ref["obj"]
        if socketio_inst is None:
            raise RuntimeError("voiceagent loaded but no socketio attribute found")
        import engineio
        log.info("Socket.IO attached at /socket.io")
        # Pass a no-op fallback — dispatcher already owns non-socket.io paths.
        return engineio.WSGIApp(socketio_inst.server, _fallback_404)

    def __call__(self, environ, start_response):
        if self._wsgi is None:
            with self._lock:
                if self._wsgi is None:
                    self._wsgi = self._build()
        return self._wsgi(environ, start_response)


def _fallback_404(environ, start_response):
    start_response("404 Not Found", [("Content-Type", "text/plain")])
    return [b"Not Found"]


# Patch LazySubApp so LazySocketIO can trigger a build without a real request.
def _build_sync(self):
    with self._lock:
        if self._wsgi is None:
            self._wsgi = self._build()
LazySubApp._build_sync = _build_sync


def _now_ms() -> int:
    import time
    return int(time.time() * 1000)


# ── Launcher (loads instantly) ──────────────────────────────────────────────
sys.path.insert(0, str(ROOT / "launcher"))
from launcher.app import app as launcher_app  # noqa: E402


# ── Compose ─────────────────────────────────────────────────────────────────
from werkzeug.middleware.dispatcher import DispatcherMiddleware

_ats_lazy   = LazySubApp("ats2026",    "/ats")
_tw_lazy    = LazySubApp("talentwiz",  "/tw")
_voice_lazy = LazySubApp("voiceagent", "/voice")

application = DispatcherMiddleware(
    launcher_app,
    {
        "/ats":       _ats_lazy,
        "/tw":        _tw_lazy,
        "/voice":     _voice_lazy,
        "/socket.io": LazySocketIO(_voice_lazy),
    },
)


# ── /ready endpoint (loads ats-only Azure check on demand) ──────────────────
from flask import jsonify

@launcher_app.route("/ready")
def _ready():
    checks = {"loaded": {k: (lazy._wsgi is not None) for k, lazy in
                         [("ats2026", _ats_lazy), ("talentwiz", _tw_lazy),
                          ("voiceagent", _voice_lazy)]}}
    return jsonify(checks), 200


# Optional warm-up endpoint — hit this from a post-deploy hook if you want
# the sub-apps loaded before real traffic arrives.
@launcher_app.route("/warmup")
def _warmup():
    out = {}
    for name, lazy in [("ats2026", _ats_lazy), ("talentwiz", _tw_lazy),
                       ("voiceagent", _voice_lazy)]:
        t0 = _now_ms()
        lazy._build_sync() if lazy._wsgi is None else None
        out[name] = {"loaded_now": True, "elapsed_ms": _now_ms() - t0}
    return jsonify(out), 200


# ── Dev entry point ─────────────────────────────────────────────────────────
def main():
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "False").lower() == "true"
    host = os.getenv("HOST", "0.0.0.0")

    # Disable Flask/Jinja template caching so template edits show on refresh
    # without a server restart.
    launcher_app.config["TEMPLATES_AUTO_RELOAD"] = True
    launcher_app.jinja_env.auto_reload = True
    launcher_app.jinja_env.cache = {}

    log.info("Agent2Hire by HourlyRecruit (lazy) starting on http://%s:%d", host, port)
    log.info("  /             → home (ready now)")
    log.info("  /ats/         → ATS 2026   (loads on first hit)")
    log.info("  /tw/          → TalentWiz  (loads on first hit)")
    log.info("  /voice/       → Voice Agent (loads on first hit)")
    log.info("  /warmup       → preload all three")

    from werkzeug.serving import run_simple
    run_simple(host, port, application, use_reloader=False, use_debugger=debug, threaded=True)


if __name__ == "__main__":
    main()

app = application
