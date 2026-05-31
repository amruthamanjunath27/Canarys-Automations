# GradientM Talent Platform

Unified launcher that serves **ATS 2026**, **TalentWiz**, and **Voice Agent** from a
single Flask process at one URL, with a branded home page at `/`.

```
http://localhost:5000/             → home page (card grid)
http://localhost:5000/ats/         → ATS 2026
http://localhost:5000/talentwiz/   → TalentWiz
http://localhost:5000/voice/       → Voice Agent (Socket.IO real-time)
```

## How it works

`run.py` uses `werkzeug.middleware.dispatcher.DispatcherMiddleware` to mount the
three existing Flask apps under URL prefixes. Each sub-app's code stays untouched
on disk — at import time we temporarily `chdir` into its folder so relative paths
(sqlite DBs, `flask_session/`, template/static folders) still resolve.

A small WSGI middleware rewrites hard-coded `redirect('/login')` responses in
voiceagent so they become `/voice/login` once mounted. Socket.IO attaches at the
composite root (`/socket.io`) and is bound to voiceagent's handlers.

## Setup

```bash
# 1) create venv + install
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt

# 2) check the root .env — secrets from all three apps are merged here
#    (see .env at project root)

# 3) run
python app.py
```

## Files added

| Path | Purpose |
|---|---|
| `app.py` | Entry point. Loads `.env`, imports each sub-app, composes via `DispatcherMiddleware`, starts Werkzeug with Socket.IO. |
| `.env` | Merged environment for all three apps. Sub-app `.env` files are left in place but ignored at runtime. |
| `requirements.txt` | Superset of the three sub-apps' requirements. |
| `launcher/app.py` | Tiny Flask app that owns `/` and renders the home page. |
| `launcher/templates/home.html` | Home-page card grid linking to each sub-app. |
| `launcher/static/launcher.css` | Home-page styles. |

## Notes / caveats

- **Socket.IO path.** Voice-agent JS uses `io()` with no path, so it connects at
  `/socket.io` (the composite root). That's fine — there's only one Socket.IO
  server in this process and its handlers live in voiceagent.
- **Hard-coded absolute links in HTML.** If any sub-app template links to
  `href="/something"` (not via `url_for`), it will hit the wrong app. All three
  apps reviewed here use `url_for`, which auto-prefixes via `SCRIPT_NAME`.
- **Session cookies are shared** across all three apps because they run in one
  process on one host. Each app reads its own session keys, so there's no
  cross-leakage of login state, but cookie size can grow — keep an eye on it.
- **TalentWiz storage** uses a different blob account than ats2026. Both
  connection strings are present in `.env`; TalentWiz reads `AZURE_STORAGE_…`
  directly. If you need the two to stay on different accounts, keep the
  per-app `.env` files in place (they'll fill in any gaps).
- **Production.** For deployment, replace `run_simple` with gunicorn + eventlet
  (the voiceagent repo already ships a `gunicorn.conf.py` you can adapt). Point
  gunicorn at `app:application` — but for Socket.IO you'll need to wire
  `engineio.WSGIApp` in a `wsgi.py` and use `eventlet` workers.
