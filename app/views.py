"""Server-rendered pages: dashboard, rooms, bookings, waitlist, stats."""

from datetime import date, datetime, time, timedelta

from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, url_for)

from . import services
from .auth import admin_required, login_required
from .models import FEATURES, Booking, Room, WaitlistEntry, db
from .services import BookingError

bp = Blueprint("main", __name__)
PER_PAGE = 10


def parse_dt(value):
    """Parse an HTML datetime-local value; return None when unusable."""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None


def parse_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- dashboard
@bp.route("/")
@login_required
def dashboard():
    now = datetime.now()
    today_start = datetime.combine(now.date(), time.min)
    today_end = today_start + timedelta(days=1)
    week_start, week_end = services.week_bounds(now)
    todays = (Booking.query.filter(Booking.status == "confirmed",
                                   Booking.start >= today_start, Booking.start < today_end)
              .order_by(Booking.start).all())
    upcoming = (Booking.query.filter(Booking.status == "confirmed",
                                     Booking.start >= now,
                                     Booking.start < now + timedelta(days=7))
                .order_by(Booking.start).limit(8).all())
    free_now = services.rooms_free_now(now)
    active_rooms = Room.query.filter_by(is_active=True).count()
    promoted = (WaitlistEntry.query.filter_by(user_id=g.user.id, status="promoted",
                                              notified=True)
                .order_by(WaitlistEntry.id.desc()).limit(3).all())
    return render_template(
        "dashboard.html", todays=todays, upcoming=upcoming, free_now=free_now,
        active_rooms=active_rooms, today=now.date(),
        week_start=week_start.date(), week_end=(week_end - timedelta(days=1)).date(),
        week_utilisation=services.utilisation_percent(week_start, week_end),
        week_booked_hours=services.booked_hours(week_start, week_end),
        promoted=promoted)


# -------------------------------------------------------------------- rooms
@bp.route("/rooms")
@login_required
def rooms():
    query = Room.query
    search = request.args.get("q", "").strip()
    min_capacity = parse_int(request.args.get("capacity"), 0)
    feature = request.args.get("feature", "").strip()
    only_available = request.args.get("available") == "1"
    if search:
        query = query.filter(db.or_(Room.name.ilike(f"%{search}%"),
                                    Room.location.ilike(f"%{search}%")))
    if min_capacity > 0:
        query = query.filter(Room.capacity >= min_capacity)
    rooms_list = query.order_by(Room.is_active.desc(), Room.name).all()
    if feature:
        rooms_list = [r for r in rooms_list if r.has_feature(feature)]
    if only_available:
        now = datetime.now()
        free_ids = {r.id for r in services.rooms_free_now(now)}
        rooms_list = [r for r in rooms_list if r.id in free_ids]
    page = max(1, parse_int(request.args.get("page"), 1))
    total_pages = max(1, (len(rooms_list) + PER_PAGE - 1) // PER_PAGE)
    page_items = rooms_list[(page - 1) * PER_PAGE: page * PER_PAGE]
    return render_template("rooms/list.html", rooms=page_items, features=FEATURES,
                           search=search, min_capacity=min_capacity or "",
                           feature=feature, only_available=only_available,
                           page=page, total_pages=total_pages)


def _room_from_form(room):
    room.name = request.form.get("name", "").strip()
    room.location = request.form.get("location", "").strip()
    room.capacity = parse_int(request.form.get("capacity"), 0)
    chosen = [f for f in request.form.getlist("features") if f in FEATURES]
    room.features = ", ".join(chosen)
    room.is_active = request.form.get("is_active") == "on"
    return room


@bp.route("/rooms/new", methods=["GET", "POST"])
@admin_required
def room_new():
    room = Room(is_active=True, capacity=6)
    if request.method == "POST":
        _room_from_form(room)
        if not room.name or room.capacity < 1:
            flash("A room needs a name and a capacity of at least 1.", "error")
        else:
            db.session.add(room)
            db.session.commit()
            flash(f"Room '{room.name}' added.", "success")
            return redirect(url_for("main.rooms"))
    return render_template("rooms/form.html", room=room, features=FEATURES, title="Add room")


@bp.route("/rooms/<int:room_id>/edit", methods=["GET", "POST"])
@admin_required
def room_edit(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    if request.method == "POST":
        _room_from_form(room)
        if not room.name or room.capacity < 1:
            flash("A room needs a name and a capacity of at least 1.", "error")
        else:
            db.session.commit()
            flash(f"Room '{room.name}' updated.", "success")
            return redirect(url_for("main.rooms"))
    return render_template("rooms/form.html", room=room, features=FEATURES, title="Edit room")


@bp.route("/rooms/<int:room_id>/delete", methods=["POST"])
@admin_required
def room_delete(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    if Booking.query.filter_by(room_id=room.id, status="confirmed").count():
        flash("This room still has confirmed bookings. Mark it inactive instead.", "error")
        return redirect(url_for("main.rooms"))
    name = room.name
    WaitlistEntry.query.filter_by(room_id=room.id).delete()
    Booking.query.filter_by(room_id=room.id).delete()
    db.session.delete(room)
    db.session.commit()
    flash(f"Room '{name}' deleted.", "success")
    return redirect(url_for("main.rooms"))


@bp.route("/rooms/<int:room_id>/calendar")
@login_required
def room_calendar(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    try:
        day = date.fromisoformat(request.args.get("date", ""))
    except ValueError:
        day = date.today()
    day_start = datetime.combine(day, time.min)
    day_end = day_start + timedelta(days=1)
    bookings = (Booking.query.filter(Booking.room_id == room.id,
                                     Booking.status == "confirmed",
                                     Booking.start < day_end, Booking.end > day_start)
                .order_by(Booking.start).all())
    # Build booked/free blocks across the 08:00-18:00 working day.
    open_at = day_start.replace(hour=8)
    close_at = day_start.replace(hour=18)
    blocks, cursor = [], open_at
    for booking in bookings:
        lo, hi = max(booking.start, open_at), min(booking.end, close_at)
        if hi <= open_at or lo >= close_at:
            continue
        if lo > cursor:
            blocks.append({"kind": "free", "start": cursor, "end": lo, "booking": None})
        blocks.append({"kind": "booked", "start": lo, "end": hi, "booking": booking})
        cursor = max(cursor, hi)
    if cursor < close_at:
        blocks.append({"kind": "free", "start": cursor, "end": close_at, "booking": None})
    return render_template("rooms/calendar.html", room=room, day=day, blocks=blocks,
                           prev_day=day - timedelta(days=1), next_day=day + timedelta(days=1))


# ----------------------------------------------------------------- bookings
@bp.route("/bookings")
@login_required
def bookings():
    scope = request.args.get("scope", "mine")
    query = Booking.query
    if scope != "all" or not g.user.is_admin:
        query = query.filter_by(organiser_id=g.user.id)
        scope = "mine"
    status = request.args.get("status", "")
    if status in ("confirmed", "cancelled"):
        query = query.filter_by(status=status)
    pagination = (query.order_by(Booking.start.desc())
                  .paginate(page=max(1, parse_int(request.args.get("page"), 1)),
                            per_page=PER_PAGE, error_out=False))
    return render_template("bookings/list.html", pagination=pagination,
                           scope=scope, status=status)


@bp.route("/bookings/new", methods=["GET", "POST"])
@login_required
def booking_new():
    rooms_list = Room.query.filter_by(is_active=True).order_by(Room.name).all()
    preselect = parse_int(request.args.get("room_id"), 0)
    if request.method == "POST":
        room = db.session.get(Room, parse_int(request.form.get("room_id"), 0))
        title = request.form.get("title", "").strip()
        attendees = parse_int(request.form.get("attendees"), 0)
        start, end = parse_dt(request.form.get("start")), parse_dt(request.form.get("end"))
        notes = request.form.get("notes", "")
        frequency = request.form.get("frequency", "none")
        if not title or start is None or end is None:
            flash("Give the booking a title and valid start and end times.", "error")
        elif frequency in ("daily", "weekly"):
            count = parse_int(request.form.get("count"), 0) or None
            until_raw = request.form.get("until", "")
            try:
                until = date.fromisoformat(until_raw) if until_raw and not count else None
            except ValueError:
                until = None
            try:
                created, skipped = services.create_recurring(
                    room, g.user, title, attendees, start, end, notes=notes,
                    frequency=frequency, count=count, until=until)
            except BookingError as exc:
                flash(str(exc), "error")
            else:
                flash(f"Series created: {len(created)} booking(s) confirmed"
                      + (f", {len(skipped)} skipped because the room was busy."
                         if skipped else "."), "success")
                for skipped_start, reason in skipped:
                    flash(f"Skipped {skipped_start:%d %b %H:%M}: {reason}", "warning")
                return redirect(url_for("main.bookings"))
        else:
            try:
                booking = services.create_booking(room, g.user, title, attendees,
                                                  start, end, notes=notes)
            except BookingError as exc:
                flash(str(exc), "error")
            else:
                flash(f"'{booking.title}' booked in {room.name}.", "success")
                return redirect(url_for("main.booking_detail", booking_id=booking.id))
    return render_template("bookings/form.html", rooms=rooms_list, booking=None,
                           preselect=preselect, title="New booking")


def _owned_booking(booking_id):
    booking = db.session.get(Booking, booking_id) or abort(404)
    if booking.organiser_id != g.user.id and not g.user.is_admin:
        abort(403)
    return booking


@bp.route("/bookings/<int:booking_id>")
@login_required
def booking_detail(booking_id):
    booking = _owned_booking(booking_id)
    series_count = 0
    if booking.series_id:
        series_count = Booking.query.filter_by(
            series_id=booking.series_id, status="confirmed").count()
    return render_template("bookings/detail.html", booking=booking,
                           series_count=series_count)


@bp.route("/bookings/<int:booking_id>/edit", methods=["GET", "POST"])
@login_required
def booking_edit(booking_id):
    booking = _owned_booking(booking_id)
    if booking.status != "confirmed":
        flash("Cancelled bookings cannot be edited.", "error")
        return redirect(url_for("main.booking_detail", booking_id=booking.id))
    rooms_list = Room.query.filter_by(is_active=True).order_by(Room.name).all()
    if request.method == "POST":
        room = db.session.get(Room, parse_int(request.form.get("room_id"), 0))
        title = request.form.get("title", "").strip()
        attendees = parse_int(request.form.get("attendees"), 0)
        start, end = parse_dt(request.form.get("start")), parse_dt(request.form.get("end"))
        if not title or start is None or end is None:
            flash("Give the booking a title and valid start and end times.", "error")
        else:
            try:
                services.validate_slot(room, attendees, start, end,
                                       allow_past=booking.start < datetime.now())
                clash = services.find_conflict(room.id, start, end, exclude_id=booking.id)
                if clash is not None:
                    raise BookingError(
                        f"{room.name} is already booked for '{clash.title}' "
                        f"({clash.start:%d %b %H:%M}–{clash.end:%H:%M}).")
            except BookingError as exc:
                flash(str(exc), "error")
            else:
                booking.room_id, booking.title = room.id, title
                booking.attendees, booking.start, booking.end = attendees, start, end
                booking.notes = request.form.get("notes", "").strip()
                db.session.commit()
                flash("Booking updated.", "success")
                return redirect(url_for("main.booking_detail", booking_id=booking.id))
    return render_template("bookings/form.html", rooms=rooms_list, booking=booking,
                           preselect=booking.room_id, title="Edit booking")


@bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@login_required
def booking_cancel(booking_id):
    booking = _owned_booking(booking_id)
    if booking.status == "confirmed":
        promoted = services.cancel_booking(booking)
        flash(f"'{booking.title}' cancelled.", "success")
        if promoted:
            flash(f"{len(promoted)} waitlisted request(s) were promoted into the freed slot.",
                  "success")
    return redirect(url_for("main.bookings"))


@bp.route("/bookings/<int:booking_id>/cancel-series", methods=["POST"])
@login_required
def booking_cancel_series(booking_id):
    booking = _owned_booking(booking_id)
    if not booking.series_id:
        flash("This booking is not part of a series.", "warning")
        return redirect(url_for("main.booking_detail", booking_id=booking.id))
    count = services.cancel_series(booking.series_id)
    flash(f"Series cancelled: {count} occurrence(s) removed.", "success")
    return redirect(url_for("main.bookings"))


# ----------------------------------------------------------------- waitlist
@bp.route("/waitlist")
@login_required
def waitlist():
    entries = (WaitlistEntry.query.filter_by(user_id=g.user.id)
               .order_by(WaitlistEntry.id.desc()).all())
    return render_template("waitlist/list.html", entries=entries)


@bp.route("/waitlist/join", methods=["GET", "POST"])
@login_required
def waitlist_join():
    rooms_list = Room.query.filter_by(is_active=True).order_by(Room.name).all()
    if request.method == "POST":
        room = db.session.get(Room, parse_int(request.form.get("room_id"), 0))
        title = request.form.get("title", "").strip()
        attendees = parse_int(request.form.get("attendees"), 0)
        start, end = parse_dt(request.form.get("start")), parse_dt(request.form.get("end"))
        if not title or start is None or end is None:
            flash("Give the request a title and valid start and end times.", "error")
        else:
            try:
                # A waitlist slot may clash (that is the point), but it must
                # still be a sane slot that fits the room.
                services.validate_slot(room, attendees, start, end)
            except BookingError as exc:
                flash(str(exc), "error")
            else:
                if services.find_conflict(room.id, start, end) is None:
                    flash("That slot is actually free — book it directly instead.", "warning")
                    return redirect(url_for("main.booking_new", room_id=room.id))
                entry = WaitlistEntry(room_id=room.id, user_id=g.user.id, title=title,
                                      attendees=attendees, start=start, end=end)
                db.session.add(entry)
                db.session.commit()
                flash(f"You are number {entry.position} on the waitlist for {room.name}.",
                      "success")
                return redirect(url_for("main.waitlist"))
    return render_template("waitlist/join.html", rooms=rooms_list)


@bp.route("/waitlist/<int:entry_id>/leave", methods=["POST"])
@login_required
def waitlist_leave(entry_id):
    entry = db.session.get(WaitlistEntry, entry_id) or abort(404)
    if entry.user_id != g.user.id and not g.user.is_admin:
        abort(403)
    if entry.status == "waiting":
        entry.status = "left"
        db.session.commit()
        flash("You left the waitlist.", "success")
    return redirect(url_for("main.waitlist"))


# -------------------------------------------------------------- availability
@bp.route("/availability", methods=["GET", "POST"])
@login_required
def availability():
    results, searched = None, False
    form = {"start": "", "end": "", "capacity": 1, "feature": ""}
    if request.method == "POST":
        start, end = parse_dt(request.form.get("start")), parse_dt(request.form.get("end"))
        capacity = parse_int(request.form.get("capacity"), 1)
        feature = request.form.get("feature", "").strip()
        form = {"start": request.form.get("start", ""), "end": request.form.get("end", ""),
                "capacity": capacity, "feature": feature}
        if start is None or end is None or end <= start:
            flash("Choose a valid time window (end after start).", "error")
        else:
            results = services.free_rooms(start, end, min_capacity=capacity,
                                          features=[feature] if feature else None)
            searched = True
    return render_template("availability.html", results=results, searched=searched,
                           features=FEATURES, form=form)


# --------------------------------------------------------------------- stats
@bp.route("/stats")
@login_required
def stats():
    now = datetime.now()
    window_start = now - timedelta(days=28)
    room_rows = []
    for room in Room.query.order_by(Room.name).all():
        room_rows.append({
            "room": room,
            "booked_hours": services.booked_hours(window_start, now, room_id=room.id),
            "utilisation": services.utilisation_percent(window_start, now, room_id=room.id),
            "bookings": Booking.query.filter(Booking.room_id == room.id,
                                             Booking.status == "confirmed",
                                             Booking.start >= window_start).count(),
        })
    return render_template(
        "stats.html", room_rows=room_rows, window_start=window_start.date(),
        window_end=now.date(), busiest=services.busiest_hours(),
        per_week=services.bookings_per_week(), cancellation_rate=services.cancellation_rate(),
        total_bookings=Booking.query.count(),
        confirmed=Booking.query.filter_by(status="confirmed").count(),
        cancelled=Booking.query.filter_by(status="cancelled").count())
