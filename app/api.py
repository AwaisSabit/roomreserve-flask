"""JSON API (session-authenticated): rooms, availability, bookings."""

from datetime import datetime

from flask import Blueprint, g, jsonify, request

from . import services
from .models import Booking, Room, db
from .services import BookingError

bp = Blueprint("api", __name__, url_prefix="/api")


def _unauthorised():
    return jsonify(error="Login required."), 401


def _parse_dt(value):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


@bp.route("/rooms")
def list_rooms():
    if g.user is None:
        return _unauthorised()
    rooms = Room.query.order_by(Room.name).all()
    return jsonify(rooms=[r.to_dict() for r in rooms])


@bp.route("/availability")
def availability():
    if g.user is None:
        return _unauthorised()
    start, end = _parse_dt(request.args.get("start")), _parse_dt(request.args.get("end"))
    if start is None or end is None or end <= start:
        return jsonify(error="Give start and end as ISO datetimes, end after start."), 400
    try:
        capacity = int(request.args.get("capacity", 1))
    except ValueError:
        return jsonify(error="capacity must be a number."), 400
    feature = request.args.get("feature", "").strip()
    rooms = services.free_rooms(start, end, min_capacity=capacity,
                                features=[feature] if feature else None)
    return jsonify(start=start.isoformat(), end=end.isoformat(),
                   free_rooms=[r.to_dict() for r in rooms])


@bp.route("/bookings", methods=["POST"])
def create_booking():
    if g.user is None:
        return _unauthorised()
    data = request.get_json(silent=True) or {}
    room = db.session.get(Room, data.get("room_id") or 0)
    start, end = _parse_dt(data.get("start")), _parse_dt(data.get("end"))
    title = str(data.get("title", "")).strip()
    if room is None:
        return jsonify(error="room_id does not match a room."), 400
    if not title or start is None or end is None:
        return jsonify(error="title, start and end are required (ISO datetimes)."), 400
    try:
        attendees = int(data.get("attendees", 1))
    except (TypeError, ValueError):
        return jsonify(error="attendees must be a number."), 400
    try:
        booking = services.create_booking(room, g.user, title, attendees, start, end,
                                          notes=str(data.get("notes", "")))
    except BookingError as exc:
        status = 409 if "already booked" in str(exc) else 400
        return jsonify(error=str(exc)), status
    return jsonify(booking=booking.to_dict()), 201


@bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
def cancel_booking(booking_id):
    if g.user is None:
        return _unauthorised()
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        return jsonify(error="Booking not found."), 404
    if booking.organiser_id != g.user.id and not g.user.is_admin:
        return jsonify(error="You can only cancel your own bookings."), 403
    if booking.status != "confirmed":
        return jsonify(error="Booking is already cancelled."), 409
    promoted = services.cancel_booking(booking)
    return jsonify(booking=booking.to_dict(), waitlist_promoted=len(promoted))


@bp.route("/bookings")
def list_my_bookings():
    if g.user is None:
        return _unauthorised()
    bookings = (Booking.query.filter_by(organiser_id=g.user.id)
                .order_by(Booking.start.desc()).limit(50).all())
    return jsonify(bookings=[b.to_dict() for b in bookings])
