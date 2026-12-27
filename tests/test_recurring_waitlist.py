from datetime import timedelta

from app import services
from app.models import Booking, Room, User, WaitlistEntry, db
from conftest import fmt, tomorrow


def _room_user(app, room_id, user_id):
    return db.session.get(Room, room_id), db.session.get(User, user_id)


def test_weekly_series_by_count(app, room, member):
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(9, 30)
        created, skipped = services.create_recurring(
            r, user, "Stand-up", 4, start, start + timedelta(minutes=30),
            frequency="weekly", count=4)
        assert len(created) == 4 and skipped == []
        assert len({b.series_id for b in created}) == 1
        assert created[1].start - created[0].start == timedelta(days=7)


def test_daily_series_by_until_date(app, room, member):
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(9)
        created, skipped = services.create_recurring(
            r, user, "Daily check", 2, start, start + timedelta(minutes=30),
            frequency="daily", until=(start + timedelta(days=2)).date())
        assert len(created) == 3 and skipped == []


def test_clashing_occurrence_is_skipped_and_reported(app, room, member, other_member):
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(10)
        # Block the second weekly occurrence.
        services.create_booking(r, db.session.get(User, other_member), "Blocker", 2,
                                start + timedelta(days=7),
                                start + timedelta(days=7, hours=1))
        created, skipped = services.create_recurring(
            r, user, "Weekly sync", 3, start, start + timedelta(hours=1),
            frequency="weekly", count=3)
        assert len(created) == 2
        assert len(skipped) == 1
        assert "Blocker" in skipped[0][1]


def test_series_count_limits(app, room, member):
    import pytest
    from app.services import BookingError
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(10)
        with pytest.raises(BookingError):
            services.create_recurring(r, user, "Too many", 2, start,
                                      start + timedelta(hours=1),
                                      frequency="daily", count=99)


def test_cancel_single_occurrence_keeps_series(app, room, member):
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(10)
        created, _ = services.create_recurring(
            r, user, "Weekly", 2, start, start + timedelta(hours=1),
            frequency="weekly", count=3)
        services.cancel_booking(created[0])
        remaining = Booking.query.filter_by(series_id=created[0].series_id,
                                            status="confirmed").count()
        assert remaining == 2


def test_cancel_whole_series(app, room, member):
    with app.app_context():
        r, user = _room_user(app, room, member)
        start = tomorrow(10)
        created, _ = services.create_recurring(
            r, user, "Weekly", 2, start, start + timedelta(hours=1),
            frequency="weekly", count=3)
        assert services.cancel_series(created[0].series_id) == 3
        assert Booking.query.filter_by(status="confirmed").count() == 0


def test_recurring_via_form(member_client, app, room):
    start = tomorrow(9, 30)
    response = member_client.post("/bookings/new", data={
        "title": "Form series", "room_id": str(room), "attendees": "3",
        "start": fmt(start), "end": fmt(start + timedelta(minutes=30)),
        "notes": "", "frequency": "weekly", "count": "3", "until": ""},
        follow_redirects=True)
    assert b"3 booking(s) confirmed" in response.data
    with app.app_context():
        assert Booking.query.filter_by(title="Form series").count() == 3


# ------------------------------------------------------------------ waitlist
def _busy_slot(app, room, member):
    start = tomorrow(10)
    with app.app_context():
        r, user = _room_user(app, room, member)
        booking = services.create_booking(r, user, "Busy meeting", 4, start,
                                          start + timedelta(hours=2))
        return booking.id, start


def test_join_waitlist_shows_position(member_client, app, room, member, other_member):
    _busy_slot(app, room, other_member)
    start = tomorrow(10, 30)
    response = member_client.post("/waitlist/join", data={
        "title": "Waiting meeting", "room_id": str(room), "attendees": "3",
        "start": fmt(start), "end": fmt(start + timedelta(hours=1))},
        follow_redirects=True)
    assert b"number 1 on the waitlist" in response.data


def test_join_waitlist_for_free_slot_points_to_booking(member_client, room):
    start = tomorrow(10)
    response = member_client.post("/waitlist/join", data={
        "title": "Actually free", "room_id": str(room), "attendees": "2",
        "start": fmt(start), "end": fmt(start + timedelta(hours=1))},
        follow_redirects=True)
    assert b"actually free" in response.data


def test_waitlist_promotion_on_cancellation(app, room, member, other_member):
    booking_id, start = _busy_slot(app, room, member)
    with app.app_context():
        entry = WaitlistEntry(room_id=room, user_id=other_member, title="Promote me",
                              attendees=3, start=start + timedelta(minutes=30),
                              end=start + timedelta(hours=1, minutes=30))
        db.session.add(entry)
        db.session.commit()
        entry_id = entry.id
        promoted = services.cancel_booking(db.session.get(Booking, booking_id))
        assert len(promoted) == 1
        entry = db.session.get(WaitlistEntry, entry_id)
        assert entry.status == "promoted" and entry.notified is True
        booking = db.session.get(Booking, entry.promoted_booking_id)
        assert booking.title == "Promote me" and booking.status == "confirmed"


def test_waitlist_not_promoted_when_slot_still_busy(app, room, member, other_member):
    start = tomorrow(10)
    with app.app_context():
        r, user = _room_user(app, room, member)
        first = services.create_booking(r, user, "First half", 2, start,
                                        start + timedelta(hours=1))
        services.create_booking(r, user, "Second half", 2, start + timedelta(hours=1),
                                start + timedelta(hours=2))
        entry = WaitlistEntry(room_id=room, user_id=other_member, title="Needs both",
                              attendees=2, start=start, end=start + timedelta(hours=2))
        db.session.add(entry)
        db.session.commit()
        promoted = services.cancel_booking(first)
        assert promoted == []
        assert db.session.get(WaitlistEntry, entry.id).status == "waiting"


def test_leave_waitlist(member_client, app, room, member, other_member):
    _busy_slot(app, room, other_member)
    with app.app_context():
        start = tomorrow(10, 30)
        entry = WaitlistEntry(room_id=room, user_id=member, title="Leaving",
                              attendees=2, start=start, end=start + timedelta(hours=1))
        db.session.add(entry)
        db.session.commit()
        entry_id = entry.id
    response = member_client.post(f"/waitlist/{entry_id}/leave", follow_redirects=True)
    assert b"You left the waitlist" in response.data
    with app.app_context():
        assert db.session.get(WaitlistEntry, entry_id).status == "left"
