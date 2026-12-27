"""Booking rules: validation, conflict detection, recurring series,
waitlist promotion, availability and utilisation statistics.

Conflict rule (half-open intervals): a booking occupies [start, end).
Two bookings clash only when start < other_end AND other_start < end,
so a meeting ending at 10:00 and another starting at 10:00 in the same
room are both fine (back-to-back is allowed).

Recurring rule: occurrences are created one by one; an occurrence that
clashes is skipped and reported, the rest of the series is still created.
Nothing is half-written for a single occurrence.
"""

import uuid
from collections import Counter
from datetime import datetime, timedelta

from .models import Booking, Room, WaitlistEntry, db

MAX_DURATION_HOURS = 12
MIN_DURATION_MINUTES = 15
WORKING_HOURS_PER_DAY = 10  # 08:00-18:00, used only as utilisation denominator


class BookingError(ValueError):
    """A booking request that cannot be accepted; message is user-facing."""


def find_conflict(room_id, start, end, exclude_id=None):
    """Return the first confirmed booking clashing with [start, end), or None."""
    query = (Booking.query
             .filter(Booking.room_id == room_id,
                     Booking.status == "confirmed",
                     Booking.start < end,
                     Booking.end > start)
             .order_by(Booking.start))
    if exclude_id is not None:
        query = query.filter(Booking.id != exclude_id)
    return query.first()


def validate_slot(room, attendees, start, end, now=None, allow_past=False):
    """Raise BookingError with a clear message if the slot itself is invalid."""
    now = now or datetime.now()
    if room is None:
        raise BookingError("Please choose a room.")
    if not room.is_active:
        raise BookingError(f"{room.name} is inactive and cannot be booked.")
    if end <= start:
        raise BookingError("End time must be after start time.")
    minutes = (end - start).total_seconds() / 60
    if minutes < MIN_DURATION_MINUTES:
        raise BookingError(f"Bookings must be at least {MIN_DURATION_MINUTES} minutes long.")
    if minutes > MAX_DURATION_HOURS * 60:
        raise BookingError(f"Bookings cannot be longer than {MAX_DURATION_HOURS} hours.")
    if not allow_past and start < now:
        raise BookingError("Bookings cannot start in the past.")
    if attendees < 1:
        raise BookingError("Attendees must be at least 1.")
    if attendees > room.capacity:
        raise BookingError(
            f"{room.name} seats {room.capacity}, so {attendees} attendees do not fit.")


def create_booking(room, organiser, title, attendees, start, end, notes="",
                   series_id=None, now=None, allow_past=False):
    validate_slot(room, attendees, start, end, now=now, allow_past=allow_past)
    clash = find_conflict(room.id, start, end)
    if clash is not None:
        raise BookingError(
            f"{room.name} is already booked for '{clash.title}' "
            f"({clash.start:%d %b %H:%M}–{clash.end:%H:%M}). "
            "Pick another time or join the waitlist.")
    booking = Booking(room_id=room.id, organiser_id=organiser.id, title=title.strip(),
                      attendees=attendees, start=start, end=end, notes=notes.strip(),
                      series_id=series_id)
    db.session.add(booking)
    db.session.commit()
    return booking


def occurrence_starts(start, frequency, count=None, until=None):
    """Start times for a series. Exactly one of count / until is used."""
    if frequency not in ("daily", "weekly"):
        raise BookingError("Recurring frequency must be daily or weekly.")
    step = timedelta(days=1 if frequency == "daily" else 7)
    starts, current = [], start
    if count is not None:
        if not 1 <= count <= 52:
            raise BookingError("A series can have between 1 and 52 occurrences.")
        for _ in range(count):
            starts.append(current)
            current += step
    elif until is not None:
        while current.date() <= until and len(starts) < 52:
            starts.append(current)
            current += step
        if not starts:
            raise BookingError("The until date is before the first occurrence.")
    else:
        raise BookingError("Give either an occurrence count or an until date.")
    return starts


def create_recurring(room, organiser, title, attendees, start, end, notes="",
                     frequency="weekly", count=None, until=None, now=None):
    """Create a series; clashing occurrences are skipped and reported.

    Returns (created_bookings, skipped) where skipped is a list of
    (start_datetime, reason) pairs.
    """
    duration = end - start
    series_id = uuid.uuid4().hex
    created, skipped = [], []
    for occ_start in occurrence_starts(start, frequency, count=count, until=until):
        try:
            created.append(create_booking(
                room, organiser, title, attendees, occ_start, occ_start + duration,
                notes=notes, series_id=series_id, now=now))
        except BookingError as exc:
            db.session.rollback()
            skipped.append((occ_start, str(exc)))
    return created, skipped


def promote_waitlist(room_id):
    """After a cancellation, promote waiting entries that now fit, oldest first.

    An entry is promoted only if its whole slot is free, the room is active
    and the party fits. Promoted entries become real bookings and are marked
    notified (shown in-app on the waitlist page; no email is sent).
    Returns the list of promoted entries.
    """
    room = db.session.get(Room, room_id)
    if room is None or not room.is_active:
        return []
    promoted = []
    waiting = (WaitlistEntry.query
               .filter_by(room_id=room_id, status="waiting")
               .order_by(WaitlistEntry.id).all())
    for entry in waiting:
        if entry.attendees > room.capacity:
            continue
        if find_conflict(room_id, entry.start, entry.end) is not None:
            continue
        booking = Booking(room_id=room_id, organiser_id=entry.user_id,
                          title=entry.title, attendees=entry.attendees,
                          start=entry.start, end=entry.end,
                          notes="Promoted from the waitlist.")
        db.session.add(booking)
        db.session.flush()
        entry.status = "promoted"
        entry.notified = True
        entry.promoted_booking_id = booking.id
        promoted.append(entry)
    if promoted:
        db.session.commit()
    return promoted


def cancel_booking(booking):
    """Cancel one booking and offer the freed slot to the waitlist."""
    booking.status = "cancelled"
    db.session.commit()
    return promote_waitlist(booking.room_id)


def cancel_series(series_id):
    """Cancel every confirmed occurrence of a series; returns how many."""
    bookings = Booking.query.filter_by(series_id=series_id, status="confirmed").all()
    room_ids = {b.room_id for b in bookings}
    for booking in bookings:
        booking.status = "cancelled"
    db.session.commit()
    for room_id in room_ids:
        promote_waitlist(room_id)
    return len(bookings)


def free_rooms(start, end, min_capacity=1, features=None):
    """Active rooms free for the whole [start, end) window, smallest first."""
    rooms = (Room.query.filter(Room.is_active.is_(True), Room.capacity >= min_capacity)
             .order_by(Room.capacity, Room.name).all())
    result = []
    for room in rooms:
        if features and not all(room.has_feature(f) for f in features):
            continue
        if find_conflict(room.id, start, end) is None:
            result.append(room)
    return result


def rooms_free_now(now=None):
    now = now or datetime.now()
    busy_ids = {b.room_id for b in Booking.query.filter(
        Booking.status == "confirmed", Booking.start <= now, Booking.end > now).all()}
    return [r for r in Room.query.filter_by(is_active=True).order_by(Room.name).all()
            if r.id not in busy_ids]


def booked_hours(start, end, room_id=None):
    """Confirmed booked hours overlapping [start, end), clipped to the window."""
    query = Booking.query.filter(Booking.status == "confirmed",
                                 Booking.start < end, Booking.end > start)
    if room_id is not None:
        query = query.filter(Booking.room_id == room_id)
    total = 0.0
    for booking in query.all():
        lo, hi = max(booking.start, start), min(booking.end, end)
        total += max(0.0, (hi - lo).total_seconds() / 3600)
    return round(total, 2)


def week_bounds(day):
    """Monday 00:00 to next Monday 00:00 for the week containing `day`."""
    monday = (day - timedelta(days=day.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday, monday + timedelta(days=7)


def utilisation_percent(start, end, room_id=None):
    """Booked hours as a share of available working hours in the same window.

    Inactive rooms never count toward the denominator. The window length in
    days is derived from the window itself, so numerator and denominator
    always describe the same period.
    """
    if room_id is not None:
        room = db.session.get(Room, room_id)
        if room is None or not room.is_active:
            return 0.0
        room_count = 1
    else:
        room_count = Room.query.filter_by(is_active=True).count()
    if room_count == 0:
        return 0.0
    days = max(1.0, (end - start).total_seconds() / 86400)
    available = room_count * days * WORKING_HOURS_PER_DAY
    return round(100 * booked_hours(start, end, room_id=room_id) / available, 1)


def busiest_hours(limit=5):
    counts = Counter(b.start.hour for b in
                     Booking.query.filter_by(status="confirmed").all())
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]


def bookings_per_week(weeks=4, today=None):
    """(week_start_date, confirmed count) for the last `weeks` weeks, oldest first."""
    today = today or datetime.now()
    this_monday, _ = week_bounds(today)
    rows = []
    for offset in range(weeks - 1, -1, -1):
        start = this_monday - timedelta(days=7 * offset)
        end = start + timedelta(days=7)
        count = Booking.query.filter(Booking.status == "confirmed",
                                     Booking.start >= start, Booking.start < end).count()
        rows.append((start.date(), count))
    return rows


def cancellation_rate():
    total = Booking.query.count()
    if total == 0:
        return 0.0
    cancelled = Booking.query.filter_by(status="cancelled").count()
    return round(100 * cancelled / total, 1)
