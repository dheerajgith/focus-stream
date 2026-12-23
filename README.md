# ⚡ FocusStream

A distraction-free, parent-controlled video streaming platform built with Flask. FocusStream replaces algorithmic feeds, Shorts, and autoplay traps with a curated, sandboxed viewing environment designed around digital well-being and circadian health.

---

## 🎯 Why FocusStream?

Modern video platforms are engineered to maximize watch time rather than intentional viewing. Opening a platform for a single educational video often spirals into endless sidebar recommendations and late-night screen fatigue—especially for younger viewers.

FocusStream solves this by separating administration from viewing: parents curate approved YouTube channels, configure screen-time and circadian schedules, and monitor viewing metrics, while children get a calm, isolated portal with zero external distractions.

---

## ✨ Key Features

- **Strict Parent–Child Isolation & Auth:** Separate portals for Parent Admin and Child profiles. Parent credentials are stored as salted password hashes (`Werkzeug`), switching to the Child profile clears admin session state, and an `@admin_required` decorator guards all administrative routes and APIs.
- **Curated YouTube Channel Sync:** Integrates with the YouTube Data API v3 to import uploads strictly from parent-approved Channel IDs into a clean local feed.
- **Circadian Rhythm Engine:** Parents set custom **Wind-Down**, **Sleep**, and **Wake** hours. Once wind-down begins, the Child Portal dynamically applies a grayscale mode to lower visual stimulation before bedtime.
- **Sandboxed Video Player:** Plays embedded videos without sidebars, comments, or recommendation grids, paired with a click-blocking overlay to prevent accidental escapes out of the player.
- **Real-Time Watch Telemetry & Alerts:** A background `/api/sync_time` heartbeat logs elapsed viewing time by YouTube category into SQLite, powers the Parent Metrics dashboard, and triggers instant push alerts via `ntfy.sh` when daily limits are reached.
- **Organic Celestial UI:** Responsive light and dark themes with persistent theme preference.

---

## 🛠️ Tech Stack

- **Backend:** Python, Flask, Flask-SQLAlchemy, Werkzeug Security
- **Database:** SQLite (local) / PostgreSQL-ready via `DATABASE_URL`
- **External APIs & Services:** YouTube Data API v3, `ntfy.sh` Push Notifications
- **Frontend:** Jinja2 Templates, Vanilla HTML/CSS/JavaScript
- **Testing & Modeling:** Selenium IDE (end-to-end automated testing), StarUML

---

## 📁 Project Structure

```text
focus-stream/
├── app.py                  # Core Flask application, models, auth, and API routes
├── requirements.txt        # Python dependencies
├── .env                    # Environment variables (excluded from Git)
├── instance/
│   └── focus_stream.db     # Auto-initialized SQLite database
└── templates/
    ├── profiles.html       # Profile selection gateway
    ├── login.html          # Parent setup & credential login
    ├── dashboard.html      # Parent control room (channels & timers)
    ├── metrics.html        # Category-wise watch time analytics
    ├── feed.html           # Child portal safe video grid
    ├── play.html           # Sandboxed video player + heartbeat tracker
    ├── search.html         # Curated local video search
    └── channel.html        # Dedicated approved channel view
