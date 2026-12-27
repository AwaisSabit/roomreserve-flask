from datetime import datetime, timedelta

import pytest

from app import create_app
from app.models import Room, User, db


@pytest.fixture()
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/test.sqlite3",
        "SECRET_KEY": "test-secret",
    })
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin(app):
    with app.app_context():
        user = User(name="Sara Malik", email="admin@example.com", role="admin")
        user.set_password("admin12345")
        db.session.add(user)
        db.session.commit()
        return user.id


@pytest.fixture()
def member(app):
    with app.app_context():
        user = User(name="Ayesha Khan", email="ayesha@example.com", role="member")
        user.set_password("member12345")
        db.session.add(user)
        db.session.commit()
        return user.id


@pytest.fixture()
def other_member(app):
    with app.app_context():
        user = User(name="Bilal Ahmed", email="bilal@example.com", role="member")
        user.set_password("member12345")
        db.session.add(user)
        db.session.commit()
        return user.id


@pytest.fixture()
def room(app):
    with app.app_context():
        r = Room(name="Indus Room", location="Lahore office, Floor 2", capacity=8,
                 features="Projector, Whiteboard")
        db.session.add(r)
        db.session.commit()
        return r.id


@pytest.fixture()
def small_room(app):
    with app.app_context():
        r = Room(name="Sutlej Room", location="Lahore office, Floor 1", capacity=2,
                 features="Natural light")
        db.session.add(r)
        db.session.commit()
        return r.id


def login(client, email, password):
    return client.post("/login", data={"email": email, "password": password},
                       follow_redirects=True)


@pytest.fixture()
def admin_client(client, admin):
    login(client, "admin@example.com", "admin12345")
    return client


@pytest.fixture()
def member_client(client, member):
    login(client, "ayesha@example.com", "member12345")
    return client


def tomorrow(hour=10, minute=0):
    base = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base + timedelta(days=1)


def fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")
