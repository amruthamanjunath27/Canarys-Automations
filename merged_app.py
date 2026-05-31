from dotenv import load_dotenv
load_dotenv()

import os
import sys
from flask import Flask, render_template

# Ensure project root is importable
BASE = os.getcwd()
sys.path.insert(0, os.path.join(BASE))

# Import the existing Flask apps from each project
import ats2026.app as ats_app_mod
import TalentWiz.app as talent_app_mod
import voiceagent.app as voice_app_mod

main = Flask(__name__, template_folder='templates', static_folder='static')
main.secret_key = os.getenv('FLASK_SECRET_KEY', 'dev-secret')


@main.route('/')
def home():
    return render_template('home.html')


# Mount the other apps under prefixes using DispatcherMiddleware
from werkzeug.middleware.dispatcher import DispatcherMiddleware

application = DispatcherMiddleware(main.wsgi_app, {
    '/ats': getattr(ats_app_mod, 'app'),
    '/tw': getattr(talent_app_mod, 'app'),
    '/voice': getattr(voice_app_mod, 'app'),
})


if __name__ == '__main__':
    # Use werkzeug dev server to serve the combined WSGI application
    from werkzeug.serving import run_simple
    run_simple('0.0.0.0', 5000, application, use_reloader=True, use_debugger=True)
