"""Launcher Flask app — serves the home page at /.

The three sub-apps (ats2026, Talentwiz, voiceagent) are mounted under
/ats, /tw, /voice by run.py using DispatcherMiddleware. This file
only owns the home-page routes and static assets for the launcher itself.
"""
from flask import Flask, render_template, redirect

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/launcher-static",
)


@app.route("/")
def home():
    apps = [
        {
            "slug": "ats",
            "name": "ATS 2026",
            "tagline": "Resume ingestion, parsing, JD mapping, and HR dashboards.",
            "url": "/ats/",
            "accent": "#1E88E5",
        },
        {
            "slug": "talentwiz",
            "name": "TalentWiz",
            "tagline": "Resume-to-JD matching, scoring reports, and PDF merging.",
            "url": "/tw/",
            "accent": "#1565C0",
        },
        {
            "slug": "voice",
            "name": "Voice Agent",
            "tagline": "AI voice screening, interview scheduling, and candidate intake.",
            "url": "/voice/",
            "accent": "#0D47A1",
        },
    ]
    return render_template("home.html", apps=apps)


@app.route("/health")
def health():
    return {"status": "ok", "service": "launcher"}, 200


@app.route("/ats")
def _ats_no_slash():
    return redirect("/ats/", code=302)


@app.route("/tw")
def _tw_no_slash():
    return redirect("/tw/", code=302)


@app.route("/voice")
def _voice_no_slash():
    return redirect("/voice/", code=302)
