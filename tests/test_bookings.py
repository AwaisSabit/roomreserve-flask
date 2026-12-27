from datetime import timedelta

import pytest

from app import services
from app.models import Booking, Room, User, db
from app.services import BookingError
from conftest import fmt, tomorrow


def book(client, room_id, start, end, title="Team sync", attendees=3):
    return client.post("/bookings/new", data={
        "title": title, "room_id": str(room_id), "attendees": str(attendees),
        "start": fmt(start), "end": fmt(end), "notes": "", "frequency": "none"},
        follow_redirects=True)


def test_member_books_a_room(member_client, app, room):
    start = tomorrow(10)
    response = book(member_client, room, start, start + timedelta(hours=1))
    assert b"booked in Indus Room" in response.data
    with app.app_context():
        assert Booking.query.count() == 1


def test_overlapping_booking_is_rejected_with_clash_name(member_client, room):
    start = tomorrow(10)
    book(member_client, room, start, start + timedelta(hours=2), title="Budget review")
    response = book(member_client, room, start + timedelta(hours=1),
                    start + timedelta(hours=3), title="Clashing meeting")
    assert b"already booked for" in response.data
    assert b"Budget review" in response.data


def test_back_to_back_bookings_are_allowed(member_client, app, room):
    start = tomorrow(10)
    book(member_client, room, start, start + timedelta(hours=1), title="First")
    response = book(member_client, room, start + timedelta(hours=1),
                    start + timedelta(hours=2), title="Second")
    assert b"booked in Indus Room" in response.data
    with app.app_context():
        assert Booking.query.filter_by(status="confirmed").count() == 2


def test_booking_ending_when_another_starts_is_allowed(member_client, room):
    start = tomorrow(11)
    book(member_client, room, start, start + timedelta(hours=1), title="Later")
    response = book(member_client, room, start - timedelta(hours=1), start, title="Earlier")
    assert b"booked in Indus Room" in response.data


@pytest.mark.parametrize("start,end,message", [
    (tomorrow(10), tomorrow(10), "End time must be after start"),
    (tomorrow(11), tomorrow(10), "End time must be after start"),
    (tomorrow(10), tomorrow(10, 10), "at least 15 minutes"),
    (tomorrow(6), tomorrow(20), "longer than 12 hours"),
])
def test_invalid_time_ranges(member_client, room, start, end, message):
    response = book(member_client, room, start, end)
    assert message.encode() in response.data


def test_booking_in_the_past_is_rejected(member_client, room):
    from datetime import datetime
    start = datetime.now() - timedelta(days=1)
    response = book(member_client, room, start, start + timedelta(hours=1))
    assert b"cannot start in the past" in response.data


def test_attendees_over_capacity_rejected(member_client, room):
    start = tomorrow(10)
    response = book(member_client, room, start, start + timedelta(hours=1), attendees=99)
    assert b"seats 8" in response.data


def test_inactive_room_cannot_be_booked(app, member, room):
    with app.app_context():
        r = db.session.get(Room, room)
        r.is_active = False
        db.session.commit()
        user = db.session.get(User, member)
        start = tomorrow(10)
        with pytest.raises(BookingError, match="inactive"):
            services.create_booking(r, user, "Nope", 2, start, start + timedelta(hours=1))


def test_cancelled_booking_frees_the_slot(member_client, app, room):
    start = tomorrow(10)
    book(member_client, room, start, start + timedelta(hours=1), title="First try")
    with app.app_context():
        booking_id = Booking.query.first().id
    member_client.post(f"/bookings/{booking_id}/cancel")
    response = book(member_client, room, start, start + timedelta(hours=1), title="Second try")
    assert b"booked in Indus Room" in response.data


def test_edit_booking_moves_it(member_client, app, room):
    start = tomorrow(10)
    book(member_client, room, start, start + timedelta(hours=1))
    with app.app_context():
        booking_id = Booking.query.first().id
    new_start = tomorrow(14)
    response = member_client.post(f"/bookings/{booking_id}/edit", data={
        "title": "Moved sync", "room_id": str(room), "attendees": "3",
        "start": fmt(new_start), "end": fmt(new_start + timedelta(hours=1)),
        "notes": ""}, follow_redirects=True)
    assert b"Booking updated" in response.data
    with app.app_context():
        assert db.session.get(Booking, booking_id).start.hour == 14


def test_edit_into_a_clash_is_rejected(member_client, app, room):
    start = tomorrow(10)
    book(member_client, room, start, start + timedelta(hours=1), title="Blocker")
    book(member_client, room, start + timedelta(hours=2),
         start + timedelta(hours=3), title="Mover")
    with app.app_context():
        mover_id = Booking.query.filter_by(title="Mover").first().id
    response = member_client.post(f"/bookings/{mover_id}/edit", data={
        "title": "Mover", "room_id": str(room), "attendees": "3",
        "start": fmt(start), "end": fmt(start + timedelta(hours=1)),
        "notes": ""}, follow_redirects=True)
    assert b"already booked for" in response.data
    assert b"Blocker" in response.data


def test_cannot_view_or_cancel_someone_elses_booking(member_client, app, room, other_member):
    with app.app_context():
        start = tomorrow(10)
        booking = Booking(room_id=room, organiser_id=other_member, title="Private",
                          attendees=2, start=start, end=start + timedelta(hours=1))
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id
    assert member_client.get(f"/bookings/{booking_id}").status_code == 403
    assert member_client.post(f"/bookings/{booking_id}/cancel").status_code == 403


def test_admin_can_cancel_any_booking(admin_client, app, room, member):
    with app.app_context():
        start = tomorrow(10)
        booking = Booking(room_id=room, organiser_id=member, title="Admin cancels",
                          attendees=2, start=start, end=start + timedelta(hours=1))
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id
    admin_client.post(f"/bookings/{booking_id}/cancel")
    with app.app_context():
        assert db.session.get(Booking, booking_id).status == "cancelled"


def test_my_bookings_only_shows_mine(member_client, app, room, member, other_member):
    with app.app_context():
        start = tomorrow(10)
        db.session.add_all([
            Booking(room_id=room, organiser_id=member, title="Mine here",
                    attendees=2, start=start, end=start + timedelta(hours=1)),
            Booking(room_id=room, organiser_id=other_member, title="Theirs there",
                    attendees=2, start=start + timedelta(hours=2),
                    end=start + timedelta(hours=3)),
        ])
        db.session.commit()
    response = member_client.get("/bookings")
    assert b"Mine here" in response.data
    assert b"Theirs there" not in response.data
