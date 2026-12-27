# RoomReserve

A meeting-room booking app built with Flask and SQLAlchemy. Rooms, bookings
with real conflict detection, recurring series, a waitlist that promotes
people automatically, availability search, a day calendar per room, usage
stats and a small JSON API — all server-rendered, no JavaScript framework.

Built as part of a 30-day portfolio challenge, Nov–Dec 2026.

## Features

- **Accounts and roles** — register, log in/out, hashed passwords, CSRF
  protection on forms, `admin` and `member` roles. Only admins manage rooms;
  members book and manage their own bookings (admins can manage any).
- **Rooms** — name, location/floor, capacity, features (projector,
  whiteboard, video conferencing, and more), active/inactive, with search and
  filters by capacity, feature and "free right now".
- **Bookings with conflict detection** — half-open interval logic, so a
  meeting ending at 10:00 and another starting at 10:00 in the same room are
  both fine. Clashes are rejected with an error naming the conflicting
  booking. Validation covers end-after-start, no bookings in the past,
  15-minute minimum, 12-hour maximum and room capacity.
- **Recurring bookings** — daily or weekly series by occurrence count or
  until date. An occurrence that clashes is skipped and reported; the rest of
  the series is still created. Cancel one occurrence or the whole series.
- **Waitlist** — join the waitlist for a busy slot, see your position, and
  get promoted automatically to a confirmed booking (marked notified in-app)
  when a cancellation frees your whole slot.
- **Availability search** — free rooms for a time window with minimum seats
  and a required feature, smallest suitable room first.
- **Day calendar** — booked/free blocks per room across the 08:00–18:00
  working day, with previous/next day navigation.
- **Dashboard** — today's bookings, rooms free right now, upcoming bookings
  (next 7 days) and this week's utilisation, each labelled with its period.
  Inactive rooms never count toward the totals.
- **Stats** — utilisation per room over the last 28 days, busiest start
  hours, confirmed bookings per week and the cancellation rate.
- **JSON API** — session-authenticated: list rooms, check availability,
  create and cancel bookings, with proper status codes (201 created, 409 on
  conflict, 400 on validation, 401 when logged out, 403 for other people's
  bookings).

## Setup and run

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app run seed             # generic demo data (safe to re-run)
python run.py                    # http://127.0.0.1:5000
```

`python -m app.seed` works instead of the Flask CLI command. Configuration
comes from environment variables with safe local defaults; see
`.env.example` (`SECRET_KEY`, `DATABASE_URL`). SQLite is the default database.

### Demo logins (after seeding)

| Role   | Email              | Password     |
|--------|--------------------|--------------|
| Admin  | admin@example.com  | admin12345   |
| Member | ayesha@example.com | member12345  |

The seed creates 6 rooms (one inactive, to show how inactive rooms are
excluded), bookings relative to today so the dashboard is alive whenever you
seed, a weekly series and a waitlist entry. Re-running the seed changes
nothing once the demo data exists.

## API examples

Log in through the web UI first (the API uses the same session cookie), then:

```bash
curl http://127.0.0.1:5000/api/rooms
curl "http://127.0.0.1:5000/api/availability?start=2027-01-05T10:00&end=2027-01-05T11:00&capacity=6&feature=Projector"
curl -X POST http://127.0.0.1:5000/api/bookings -H "Content-Type: application/json" \
  -d '{"room_id": 1, "title": "Planning", "attendees": 4,
       "start": "2027-01-05T10:00", "end": "2027-01-05T11:00"}'
curl -X POST http://127.0.0.1:5000/api/bookings/1/cancel
```

## Tests

```bash
python -m pytest -q
```

The suite covers auth and roles, room management, conflict detection
(including back-to-back bookings), recurring series with skipped
occurrences, waitlist promotion, availability, the API, stats and the seeded
dashboard.

## Project layout

```
app/
  __init__.py   application factory, CSRF, error pages, seed CLI
  models.py     User, Room, Booking, WaitlistEntry
  services.py   conflict detection, recurring, waitlist, availability, stats
  auth.py       login, register, role decorators
  views.py      dashboard, rooms, bookings, waitlist, availability, stats
  api.py        JSON API
  seed.py       demo data
  templates/    server-rendered pages
  static/       CSS (light/dark via prefers-color-scheme) and small JS
tests/          pytest suite
run.py          development entry point
```

## Honest limits

- Times are naive local times — there is no timezone handling, so a team
  spread across timezones would need that added.
- Waitlist promotion notifies in-app only; no email or messaging is sent.
- No calendar sync (Google/Outlook), no invite emails, no approval workflow.
- Utilisation assumes a 10-hour working day (08:00–18:00) as its denominator;
  bookings outside those hours still count in the numerator.
- SQLite and the Flask development server are for local use; a real
  deployment should use a production server and database, and set a strong
  `SECRET_KEY`.
- The interface is responsive and follows the system light/dark setting, but
  it has not had a visual browser check or an accessibility audit.

## License

MIT — see [LICENSE](LICENSE).
