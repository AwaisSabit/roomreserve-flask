"""Database models for RoomReserve."""

from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

FEATURES = ["Projector", "Whiteboard", "Video conferencing", "TV screen",
            "Conference phone", "Natural light", "Wheelchair accessible"]


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="member")  # admin|member
    created_at = db.Column(db.DateTime, default=utcnow)

    bookings = db.relationship("Booking", back_populates="organiser")
    waitlist_entries = db.relationship("WaitlistEntry", back_populates="user")

    @property
    def is_admin(self):
        return self.role == "admin"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    location = db.Column(db.String(160), nullable=False, default="")
    capacity = db.Column(db.Integer, nullable=False, default=4)
    features = db.Column(db.String(500), nullable=False, default="")  # comma separated
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    bookings = db.relationship("Booking", back_populates="room")

    @property
    def feature_list(self):
        return [f.strip() for f in (self.features or "").split(",") if f.strip()]

    def has_feature(self, feature):
        return feature.lower() in [f.lower() for f in self.feature_list]

    def to_dict(self):
        return {"id": self.id, "name": self.name, "location": self.location,
                "capacity": self.capacity, "features": self.feature_list,
                "is_active": self.is_active}


class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=False, index=True)
    organiser_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    attendees = db.Column(db.Integer, nullable=False, default=1)
    start = db.Column(db.DateTime, nullable=False, index=True)
    end = db.Column(db.DateTime, nullable=False, index=True)
    notes = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="confirmed")  # confirmed|cancelled
    series_id = db.Column(db.String(36), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    room = db.relationship("Room", back_populates="bookings")
    organiser = db.relationship("User", back_populates="bookings")

    @property
    def duration_minutes(self):
        return int((self.end - self.start).total_seconds() // 60)

    def to_dict(self):
        return {"id": self.id, "room_id": self.room_id, "room": self.room.name if self.room else None,
                "organiser": self.organiser.name if self.organiser else None,
                "title": self.title, "attendees": self.attendees,
                "start": self.start.isoformat(), "end": self.end.isoformat(),
                "notes": self.notes, "status": self.status, "series_id": self.series_id}


class WaitlistEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    attendees = db.Column(db.Integer, nullable=False, default=1)
    start = db.Column(db.DateTime, nullable=False)
    end = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="waiting")  # waiting|promoted|left
    notified = db.Column(db.Boolean, nullable=False, default=False)
    promoted_booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    room = db.relationship("Room")
    user = db.relationship("User", back_populates="waitlist_entries")

    @property
    def position(self):
        """1-based place among still-waiting entries for the same room, oldest first."""
        if self.status != "waiting":
            return None
        ahead = (WaitlistEntry.query
                 .filter(WaitlistEntry.room_id == self.room_id,
                         WaitlistEntry.status == "waiting",
                         WaitlistEntry.id < self.id).count())
        return ahead + 1
