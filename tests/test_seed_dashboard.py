from app.models import Booking, Room, User, WaitlistEntry
from app.seed import seed_demo
from conftest import login


def test_seed_creates_demo_world(app):
    with app.app_context():
        assert seed_demo() is True
        assert User.query.count() == 3
        assert Room.query.count() == 6
        assert Room.query.filter_by(is_active=True).count() == 5
        assert Booking.query.filter_by(status="confirmed").count() >= 10
        assert WaitlistEntry.query.filter_by(status="waiting").count() == 1
        series = Booking.query.filter(Booking.series_id.isnot(None)).all()
        assert len(series) == 4


def test_seed_is_safe_to_rerun(app):
    with app.app_context():
        assert seed_demo() is True
        counts = (User.query.count(), Room.query.count(), Booking.query.count())
        assert seed_demo() is False
        assert (User.query.count(), Room.query.count(), Booking.query.count()) == counts


def test_seeded_dashboard_first_view(app, client):
    with app.app_context():
        seed_demo()
    login(client, "admin@example.com", "admin12345")
    response = client.get("/")
    assert response.status_code == 200
    body = response.data.decode()
    # Headline cards are present and labelled with their period/scope.
    assert "Bookings today" in body
    assert "Rooms free right now" in body
    assert "of 5" in body  # 5 active rooms; the inactive one never counts
    assert "Utilisation this week" in body
    assert "Upcoming bookings" in body
    assert "Sprint planning" in body  # seeded for today


def test_seeded_member_login_and_pages(app, client):
    with app.app_context():
        seed_demo()
    login(client, "ayesha@example.com", "member12345")
    for path in ["/", "/rooms", "/bookings", "/bookings/new",
                 "/availability", "/waitlist", "/stats"]:
        assert client.get(path).status_code == 200, path


def test_dashboard_numbers_agree_with_database(app, client):
    from datetime import datetime, time, timedelta
    with app.app_context():
        seed_demo()
        today_start = datetime.combine(datetime.now().date(), time.min)
        expected_today = Booking.query.filter(
            Booking.status == "confirmed",
            Booking.start >= today_start,
            Booking.start < today_start + timedelta(days=1)).count()
    login(client, "admin@example.com", "admin12345")
    body = client.get("/").data.decode()
    assert f'<p class="big">{expected_today}</p>' in body
    assert expected_today == 3
