"""RoomReserve application factory."""

import os
import secrets

import click
from flask import Flask, Response, abort, render_template, request, session

from .models import db

FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='12' fill='#2563eb'/>"
    "<rect x='12' y='16' width='40' height='36' rx='4' fill='#ffffff'/>"
    "<rect x='12' y='16' width='40' height='10' rx='4' fill='#f59e0b'/>"
    "<circle cx='24' cy='38' r='4' fill='#2563eb'/>"
    "<circle cx='40' cy='38' r='4' fill='#16a34a'/></svg>"
)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "DATABASE_URL", "sqlite:///roomreserve.sqlite3"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        CSRF_ENABLED=True,
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    from . import api, auth, views
    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)
    app.register_blueprint(api.bp)

    # ------------------------------------------------------------- CSRF
    @app.before_request
    def csrf_protect():
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        if request.path.startswith("/api/"):
            return None  # JSON API relies on session cookie + SameSite=Lax
        token = session.get("csrf_token", "")
        sent = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token, sent):
            abort(400, "Invalid or missing CSRF token. Reload the page and try again.")
        return None

    @app.context_processor
    def inject_csrf():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return {"csrf_token": session["csrf_token"]}

    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)

    @app.route("/favicon.ico")
    def favicon():
        return Response(FAVICON_SVG, mimetype="image/svg+xml")

    # ------------------------------------------------------- error pages
    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    # ------------------------------------------------------------- CLI
    @app.cli.command("seed")
    def seed_command():
        """Load generic demo users, rooms and bookings (safe to re-run)."""
        from .seed import ADMIN_EMAIL, ADMIN_PASSWORD, MEMBER_EMAIL, MEMBER_PASSWORD, seed_demo
        created = seed_demo()
        click.echo("Demo data created." if created
                   else "Demo data already present; nothing changed.")
        click.echo(f"Admin:  {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
        click.echo(f"Member: {MEMBER_EMAIL} / {MEMBER_PASSWORD}")

    with app.app_context():
        db.create_all()

    return app
