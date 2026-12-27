from datetime import datetime, timedelta

from app import services
from app.models import Booking, Room, db
from conftest import fmt, login, tomorrow


def _book(app, room_id, user_id, start, hours=1, title="Busy"):
    with app.app_context():
        booking = Booking(room_id=room_id, organiser_id=user_id, title=title,
                          attendees=2, start=start, end=start + timedelta(hours=hours))
        db.session.add(booking)
        db.session.commit()
        return booking.id


def test_availability_excludes_busy_room(app, member_client, room, small_room, member):
    start = tomorrow(10)
    _book(app, room, member, start, hours=2)
    response = member_client.post("/availability", data={
        "start": fmt(start), "end": fmt(start + timedelta(hours=1)),
        "capacity": "1", "feature": ""})
    assert b"Sutlej Room" in response.data
    assert b"Indus Room" not in response.data.split(b"Free rooms")[1]


def test_availability_capacity_and_feature_filters(app, room, small_room):
    start = tomorrow(10)
    with app.app_context():
        big = services.free_rooms(start, start + timedelta(hours=1), min_capacity=5)
        assert [r.name for r in big] == ["Indus Room"]
        with_projector = services.free_rooms(start, start + timedelta(hours=1),
                                             features=["Projector"])
        assert [r.name for r in with_projector] == ["Indus Room"]
        none = services.free_rooms(start, start + timedelta(hours=1),
                                   features=["Video conferencing"])
        assert none == []


def test_availability_back_to_back_window_is_free(app, room, member):
    start = tomorrow(10)
    _book(app, room, member, start, hours=1)
    with app.app_context():
        free = services.free_rooms(start + timedelta(hours=1),
                                   start + timedelta(hours=2))
        assert room in [r.id for r in free]


def test_inactive_room_never_available(app, room):
    start = tomorrow(10)
    with app.app_context():
        db.session.get(Room, room).is_active = False
        db.session.commit()
        assert services.free_rooms(start, start + timedelta(hours=1)) == []
        assert services.rooms_free_now() == []


def test_calendar_shows_booked_block(member_client, app, room, member):
    start = tomorrow(10)
    _book(app, room, member, start, hours=1, title="Calendar meeting")
    response = member_client.get(
        f"/rooms/{room}/calendar?date={start.date().isoformat()}")
    assert b"Calendar meeting" in response.data
    assert b"Booked" in response.data and b"Free" in response.data


# ----------------------------------------------------------------------- API
def test_api_requires_login(client):
    assert client.get("/api/rooms").status_code == 401
    assert client.post("/api/bookings", json={}).status_code == 401


def test_api_list_rooms(member_client, room):
    data = member_client.get("/api/rooms").get_json()
    assert data["rooms"][0]["name"] == "Indus Room"
    assert "Projector" in data["rooms"][0]["features"]


def test_api_availability(member_client, room, small_room):
    start = tomorrow(10)
    response = member_client.get("/api/availability", query_string={
        "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
        "capacity": 5})
    assert response.status_code == 200
    names = [r["name"] for r in response.get_json()["free_rooms"]]
    assert names == ["Indus Room"]


def test_api_availability_bad_window(member_client):
    assert member_client.get("/api/availability").status_code == 400


def test_api_create_and_cancel_booking(member_client, room):
    start = tomorrow(10)
    response = member_client.post("/api/bookings", json={
        "room_id": room, "title": "API meeting", "attendees": 3,
        "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()})
    assert response.status_code == 201
    booking_id = response.get_json()["booking"]["id"]
    cancel = member_client.post(f"/api/bookings/{booking_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.get_json()["booking"]["status"] == "cancelled"
    again = member_client.post(f"/api/bookings/{booking_id}/cancel")
    assert again.status_code == 409


def test_api_conflict_returns_409(member_client, room):
    start = tomorrow(10)
    payload = {"room_id": room, "title": "First", "attendees": 2,
               "start": start.isoformat(),
               "end": (start + timedelta(hours=1)).isoformat()}
    assert member_client.post("/api/bookings", json=payload).status_code == 201
    payload["title"] = "Second"
    response = member_client.post("/api/bookings", json=payload)
    assert response.status_code == 409
    assert "already booked" in response.get_json()["error"]


def test_api_validation_returns_400(member_client, room):
    start = tomorrow(10)
    response = member_client.post("/api/bookings", json={
        "room_id": room, "title": "Too big", "attendees": 99,
        "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()})
    assert response.status_code == 400
    assert member_client.post("/api/bookings", json={
        "room_id": 9999, "title": "Ghost", "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat()}).status_code == 400


def test_api_cancel_someone_elses_booking_is_403(app, client, room, member, other_member):
    booking_id = _book(app, room, other_member, tomorrow(10))
    login(client, "ayesha@example.com", "member12345")
    assert client.post(f"/api/bookings/{booking_id}/cancel").status_code == 403
    assert client.post("/api/bookings/9999/cancel").status_code == 404


# --------------------------------------------------------------------- stats
def test_utilisation_same_period_and_inactive_excluded(app, room, small_room, member):
    now = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    week_start, week_end = services.week_bounds(now)
    _book(app, room, member, week_start + timedelta(days=1, hours=9), hours=7,
          title="Long workshop")
    with app.app_context():
        # 7 booked hours / (2 active rooms x 7 days x 10h) = 5.0%
        assert services.utilisation_percent(week_start, week_end) == 5.0
        db.session.get(Room, small_room).is_active = False
        db.session.commit()
        # Inactive room leaves the denominator: 7 / (1 x 7 x 10) = 10.0%
        assert services.utilisation_percent(week_start, week_end) == 10.0
        assert services.utilisation_percent(week_start, week_end, room_id=small_room) == 0.0


def test_stats_page_loads_with_numbers(member_client, app, room, member):
    _book(app, room, member, tomorrow(10), title="Stats meeting")
    response = member_client.get("/stats")
    assert response.status_code == 200
    assert b"Utilisation per room" in response.data
    assert b"Cancellation rate" in response.data
    assert b"Indus Room" in response.data


def test_cancellation_rate_and_busiest_hours(app, room, member):
    start = tomorrow(10)
    _book(app, room, member, start, title="Kept")
    cancelled_id = _book(app, room, member, start + timedelta(hours=2), title="Dropped")
    with app.app_context():
        booking = db.session.get(Booking, cancelled_id)
        booking.status = "cancelled"
        db.session.commit()
        assert services.cancellation_rate() == 50.0
        assert services.busiest_hours()[0] == (10, 1)
        per_week = services.bookings_per_week()
        assert len(per_week) == 4
        # A booking inside the current week is counted in the last bucket,
        # regardless of which weekday the suite runs on.
        monday, _ = services.week_bounds(datetime.now())
        db.session.add(Booking(room_id=room, organiser_id=member, title="This week",
                               attendees=2, start=monday + timedelta(hours=9),
                               end=monday + timedelta(hours=10)))
        db.session.commit()
        assert services.bookings_per_week()[-1][1] >= 1
