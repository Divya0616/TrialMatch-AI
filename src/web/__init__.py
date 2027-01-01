"""Builds the Flask application."""

import secrets

from flask import Flask, abort, render_template, request, session

from src import demo_client, trials_api
from src.config import load_settings
from src.database import Database
from src.services import TrialService
from src.web.routes import pages


def create_app(overrides=None, client=None):
    """Create a configured app. Tests pass their own settings and API client."""
    app = Flask(__name__)
    app.config.update(load_settings())
    app.config.update(overrides or {})

    demo = app.config["DEMO_MODE"]
    path = app.config["DATABASE_PATH"]
    if demo and path.endswith(".db"):
        path = path.removesuffix(".db") + "-demo.db"  # keep fictional data separate
    app.extensions["trials"] = TrialService(
        Database(path),
        client or (demo_client if demo else trials_api),
        app.config["CACHE_HOURS"],
    )
    app.register_blueprint(pages)

    def form_token():
        """A secret value that proves a form was sent from our own page."""
        return session.setdefault("form_token", secrets.token_hex(16))

    @app.before_request
    def check_form_token():
        if request.method == "POST":
            sent = request.form.get("form_token", "")
            expected = session.get("form_token", "")
            if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
                abort(400, "The form has expired. Go back, reload the page and try again.")

    @app.context_processor
    def template_values():
        return {"form_token": form_token, "demo_mode": demo}

    @app.template_filter("words")
    def words(value):
        """RECRUITING -> Recruiting, NOT_YET_RECRUITING -> Not yet recruiting."""
        return (value or "Not stated").replace("_", " ").capitalize()

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def show_error(error):
        messages = {
            404: "This page, profile or trial does not exist.",
            405: "That address cannot be used this way.",
            413: "The form is too large.",
            500: "Something went wrong in the app. The terminal shows the details.",
        }
        message = messages.get(error.code, error.description)
        if request.path.startswith("/api/"):
            return {"error": message}, error.code
        return render_template("error.html", message=message), error.code

    return app
