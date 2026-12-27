from app.models import Room, db


def test_admin_creates_room(admin_client, app):
    response = admin_client.post("/rooms/new", data={
        "name": "Ravi Room", "location": "Floor 2", "capacity": "6",
        "features": ["TV screen", "Whiteboard"], "is_active": "on"},
        follow_redirects=True)
    assert b"Ravi Room" in response.data
    with app.app_context():
        room = Room.query.filter_by(name="Ravi Room").first()
        assert room.capacity == 6
        assert room.has_feature("tv screen")


def test_member_cannot_create_room(member_client):
    response = member_client.post("/rooms/new", data={
        "name": "Sneaky Room", "capacity": "4"})
    assert response.status_code == 403


def test_room_requires_name_and_capacity(admin_client):
    response = admin_client.post("/rooms/new", data={
        "name": "", "capacity": "0"}, follow_redirects=True)
    assert b"needs a name and a capacity" in response.data


def test_admin_edits_and_deactivates_room(admin_client, app, room):
    admin_client.post(f"/rooms/{room}/edit", data={
        "name": "Indus Room", "location": "Floor 5", "capacity": "10",
        "features": ["Projector"]})  # no is_active -> inactive
    with app.app_context():
        updated = db.session.get(Room, room)
        assert updated.location == "Floor 5"
        assert updated.capacity == 10
        assert updated.is_active is False


def test_room_search_and_filters(member_client, room, small_room):
    assert b"Indus Room" in member_client.get("/rooms?q=indus").data
    assert b"Sutlej Room" not in member_client.get("/rooms?q=indus").data
    assert b"Sutlej Room" not in member_client.get("/rooms?capacity=5").data
    assert b"Indus Room" in member_client.get("/rooms?feature=Projector").data
    assert b"Sutlej Room" not in member_client.get("/rooms?feature=Projector").data


def test_room_calendar_shows_free_blocks(member_client, room):
    response = member_client.get(f"/rooms/{room}/calendar")
    assert response.status_code == 200
    assert b"08:00" in response.data and b"Free" in response.data


def test_delete_room_with_confirmed_booking_is_refused(admin_client, app, room, member):
    from datetime import timedelta
    from conftest import tomorrow
    from app.models import Booking
    with app.app_context():
        start = tomorrow(10)
        db.session.add(Booking(room_id=room, organiser_id=member, title="Keep me",
                               attendees=2, start=start, end=start + timedelta(hours=1)))
        db.session.commit()
    response = admin_client.post(f"/rooms/{room}/delete", follow_redirects=True)
    assert b"still has confirmed bookings" in response.data
    with app.app_context():
        assert db.session.get(Room, room) is not None


def test_delete_empty_room(admin_client, app, room):
    admin_client.post(f"/rooms/{room}/delete")
    with app.app_context():
        assert db.session.get(Room, room) is None
