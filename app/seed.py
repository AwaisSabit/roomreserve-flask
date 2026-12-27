"""Demo seed data: generic users, rooms and bookings relative to today.

Run with `flask --app run seed` or `python -m app.seed`.
Safe to re-run: if the demo admin already exists, nothing is duplicated
and the existing data is left untouched.
"""

from datetime import datetime, time, timedelta

from .models import Booking, Room, User, WaitlistEntry, db

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "admin12345"
MEMBER_EMAIL = "ayesha@example.com"
MEMBER_PASSWORD = "member12345"


def seed_demo():
    """Create demo data once. Returns True if data was created."""
    if User.query.filter_by(email=ADMIN_EMAIL).first() is not None:
        return False

    admin = User(name="Sara Malik", email=ADMIN_EMAIL, role="admin")
    admin.set_password(ADMIN_PASSWORD)
    member = User(name="Ayesha Khan", email=MEMBER_EMAIL, role="member")
    member.set_password(MEMBER_PASSWORD)
    bilal = User(name="Bilal Ahmed", email="bilal@example.com", role="member")
    bilal.set_password(MEMBER_PASSWORD)
    db.session.add_all([admin, member, bilal])

    rooms = [
        Room(name="Indus Room", location="Lahore office, Floor 2", capacity=12,
             features="Projector, Whiteboard, Video conferencing"),
        Room(name="Ravi Room", location="Lahore office, Floor 2", capacity=6,
             features="TV screen, Whiteboard"),
        Room(name="Chenab Room", location="Lahore office, Floor 3", capacity=4,
             features="Whiteboard, Natural light"),
        Room(name="Jhelum Room", location="Lahore office, Floor 3", capacity=20,
             features="Projector, Video conferencing, Conference phone, Wheelchair accessible"),
        Room(name="Sutlej Room", location="Lahore office, Floor 1", capacity=2,
             features="Natural light"),
        Room(name="Karakoram Room", location="Lahore office, Floor 4", capacity=8,
             features="Projector, TV screen", is_active=False),
    ]
    db.session.add_all(rooms)
    db.session.flush()
    indus, ravi, chenab, jhelum, sutlej, _inactive = rooms

    today = datetime.now().date()

    def at(day_offset, hour, minute=0):
        return datetime.combine(today + timedelta(days=day_offset), time(hour, minute))

    bookings = [
        # Today, so the dashboard is alive whenever this is seeded.
        Booking(room_id=indus.id, organiser_id=member.id, title="Sprint planning",
                attendees=8, start=at(0, 9), end=at(0, 10, 30), notes="Bring the roadmap."),
        Booking(room_id=ravi.id, organiser_id=bilal.id, title="Design review",
                attendees=4, start=at(0, 11), end=at(0, 12)),
        Booking(room_id=chenab.id, organiser_id=member.id, title="Interview panel",
                attendees=3, start=at(0, 14), end=at(0, 15)),
        Booking(room_id=jhelum.id, organiser_id=admin.id, title="All-hands briefing",
                attendees=16, start=at(1, 10), end=at(1, 11, 30)),
        Booking(room_id=sutlej.id, organiser_id=bilal.id, title="One-to-one",
                attendees=2, start=at(1, 13), end=at(1, 13, 30)),
        Booking(room_id=indus.id, organiser_id=admin.id, title="Budget workshop",
                attendees=10, start=at(2, 9), end=at(2, 12)),
        Booking(room_id=ravi.id, organiser_id=member.id, title="Cancelled demo booking",
                attendees=3, start=at(-1, 10), end=at(-1, 11), status="cancelled"),
    ]
    # A weekly series starting tomorrow: four stand-ups in the Ravi Room.
    import uuid
    series_id = uuid.uuid4().hex
    for week in range(4):
        bookings.append(Booking(
            room_id=ravi.id, organiser_id=member.id, title="Weekly team stand-up",
            attendees=5, start=at(1 + 7 * week, 9, 30), end=at(1 + 7 * week, 10),
            series_id=series_id))
    db.session.add_all(bookings)

    # Someone waiting for today's busy Indus Room slot.
    db.session.add(WaitlistEntry(
        room_id=indus.id, user_id=bilal.id, title="Client call (waitlisted)",
        attendees=6, start=at(0, 9, 30), end=at(0, 10, 30)))
    db.session.commit()
    return True


def main():
    from . import create_app
    app = create_app()
    with app.app_context():
        created = seed_demo()
    print("Demo data created." if created else "Demo data already present; nothing changed.")
    print(f"Admin:  {ADMIN_EMAIL} / {ADMIN_PASSWORD}")
    print(f"Member: {MEMBER_EMAIL} / {MEMBER_PASSWORD}")


if __name__ == "__main__":
    main()
