import os
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
import requests
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv()  # Load variables from .env into the environment
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")

# Mapping of common YouTube Category IDs to custom dashboard names
YOUTUBE_CATEGORY_MAP = {
    "1":  "Film & Animation",
    "2":  "Autos & Vehicles",
    "10": "Music & Art",
    "15": "Pets & Animals",
    "17": "Sports",
    "19": "Travel & Events",
    "20": "Gaming",
    "22": "People & Blogs",
    "23": "Comedy",
    "24": "Entertainment",
    "25": "News & Politics",
    "26": "Howto & Style",
    "27": "Education & Academics",
    "28": "Science & Tech",
    "29": "Nonprofits & Activism",
}

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "focus-stream-organic-celestial-key-2026")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///focus_stream.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# ── Models ──────────────────────────────────────────────────────────────────

class Profile(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    name           = db.Column(db.String(64), nullable=False)
    role           = db.Column(db.String(16), nullable=False)  # 'parent' or 'kid'
    email          = db.Column(db.String(120), unique=True, nullable=True)  # Registered Parent Admin Email
    password_hash  = db.Column(db.String(256), nullable=True)  # Hashed password for Parent Admin
    pin            = db.Column(db.String(8),  nullable=True)   # 4-digit PIN for parent profiles
    wind_down_hour            = db.Column(db.Integer, default=18, nullable=True)
    sleep_hour                = db.Column(db.Integer, default=20, nullable=True)
    wake_hour                 = db.Column(db.Integer, default=6,  nullable=True)
    watch_limit_minutes       = db.Column(db.Integer, default=60, nullable=True)
    current_watch_time_seconds = db.Column(db.Integer, default=0,  nullable=True)

    category_metrics = db.relationship("CategoryMetric", backref="profile", lazy=True)

    def __repr__(self):
        return f"<Profile {self.name} ({self.role}) {self.email or ''}>"


class CategoryMetric(db.Model):
    id                 = db.Column(db.Integer, primary_key=True)
    profile_id         = db.Column(db.Integer, db.ForeignKey("profile.id"), nullable=False)
    category_name      = db.Column(db.String(128), nullable=False)
    watch_time_seconds = db.Column(db.Integer, default=0, nullable=False)

    def __repr__(self):
        return f"<CategoryMetric {self.category_name}: {self.watch_time_seconds}s>"


class Channel(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    channel_id = db.Column(db.String(64),  unique=True, nullable=False)
    title      = db.Column(db.String(256), nullable=False)
    videos     = db.relationship("Video", backref="channel", lazy=True)

    def __repr__(self):
        return f"<Channel {self.title}>"


class Video(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    video_id      = db.Column(db.String(64),  unique=True, nullable=False)
    title         = db.Column(db.String(512), nullable=False)
    thumbnail_url = db.Column(db.String(512), nullable=False)
    channel_id    = db.Column(db.Integer, db.ForeignKey("channel.id"), nullable=False)

    def __repr__(self):
        return f"<Video {self.title}>"


# ── Helpers ──────────────────────────────────────────────────────────────────

def fetch_uploads_playlist(channel_id: str) -> str | None:
    """Return the 'Uploads' playlist ID for a given YouTube channel ID."""
    url = "https://www.googleapis.com/youtube/v3/channels"
    params = {
        "part": "contentDetails",
        "id":   channel_id,
        "key":  YOUTUBE_API_KEY,
    }
    resp = requests.get(url, params=params, timeout=10)
    data = resp.json()
    items = data.get("items", [])
    if not items:
        return None
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def fetch_latest_videos(playlist_id: str, max_results: int = 10) -> list[dict]:
    """Return up to max_results videos from a playlist."""
    url = "https://www.googleapis.com/youtube/v3/playlistItems"
    params = {
        "part":       "snippet",
        "playlistId": playlist_id,
        "maxResults": max_results,
        "key":        YOUTUBE_API_KEY,
    }
    resp = requests.get(url, params=params, timeout=10)
    data = resp.json()
    videos = []
    for item in data.get("items", []):
        snippet = item["snippet"]
        vid_id  = snippet["resourceId"]["videoId"]
        title   = snippet["title"]
        thumb   = (
            snippet.get("thumbnails", {})
                   .get("high", {})
                   .get("url", "")
            or snippet.get("thumbnails", {})
                      .get("default", {})
                      .get("url", "")
        )
        videos.append({"video_id": vid_id, "title": title, "thumbnail_url": thumb})
    return videos


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    profiles = Profile.query.all()
    return render_template("profiles.html", profiles=profiles)


# ── Anti-Gravity Security Lock: Decorator ───────────────────────────────────

def admin_required(f):
    """
    Anti-Gravity Route Decorator:
    Strictly locks down administrative routes against unverified access.
    Requires role == 'parent', active Parent Admin session, and stored credential match in SQLite.
    - API / JSON requests: Returns strict 403 Forbidden response.
    - Web / UI requests: Redirects kid sessions to the Child Portal (feed), otherwise to /login.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        is_parent_role = session.get("role") == "parent"
        is_authenticated = session.get("admin_authenticated") is True
        admin_email = session.get("admin_email")

        # Zero-Trust verification against database parent profile
        parent_verified = False
        if is_parent_role and is_authenticated and admin_email:
            matched_profile = Profile.query.filter_by(
                role="parent",
                email=admin_email.strip().lower(),
            ).first()
            if matched_profile and matched_profile.password_hash:
                parent_verified = True

        if not (is_parent_role and is_authenticated and parent_verified):
            # API endpoint defense: Strict 403 Forbidden
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({
                    "error": "Forbidden",
                    "status": 403,
                    "message": "Anti-Gravity Lock: Administrator authorization required."
                }), 403

            # Web portal defense: Keep kid sessions in the Child Portal, others go to login
            if session.get("role") == "kid":
                flash("Access denied: Parent Admin authentication is required.", "error")
                return redirect(url_for("feed"))

            flash("Anti-Gravity Security: Administrator authentication required to access this portal.", "error")
            return redirect(url_for("login"))

        return f(*args, **kwargs)
    return decorated_function


@app.route("/login", methods=["GET", "POST"])
def login():
    """Local email-and-password setup (first time) and login for Parent Admin."""
    parent = Profile.query.filter_by(role="parent").first()
    if not parent:
        flash("Parent profile not found.", "error")
        return redirect(url_for("index"))

    is_setup = not parent.password_hash

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if is_setup:
            # Mode A — First-Time Setup
            confirm_password = request.form.get("confirm_password", "")
            if not email:
                flash("Please enter a valid email address.", "error")
                return redirect(url_for("login"))
            if len(password) < 6:
                flash("Password must be at least 6 characters long.", "error")
                return redirect(url_for("login"))
            if password != confirm_password:
                flash("Passwords do not match.", "error")
                return redirect(url_for("login"))

            parent.email = email
            parent.password_hash = generate_password_hash(password)
            db.session.commit()

            session.clear()
            session["admin_authenticated"] = True
            session["admin_email"] = parent.email
            session["role"] = "parent"
            session["profile_name"] = parent.name
            session["profile_id"] = parent.id

            flash("Parent credentials saved successfully!", "success")
            return redirect(url_for("dashboard"))

        # Mode B — Returning Parent Login
        stored_email = parent.email.strip().lower() if parent.email else ""
        if stored_email and email == stored_email and check_password_hash(parent.password_hash, password):
            session.clear()
            session["admin_authenticated"] = True
            session["admin_email"] = parent.email
            session["role"] = "parent"
            session["profile_name"] = parent.name
            session["profile_id"] = parent.id

            flash("Signed in as Parent Admin.", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")
        return redirect(url_for("login"))

    return render_template("login.html", is_setup=is_setup)


@app.route("/auth", methods=["POST"])
def auth():
    profile_id = request.form.get("profile_id")

    profile = db.session.get(Profile, profile_id) if profile_id else None
    if not profile:
        role = request.form.get("role")
        if role:
            profile = Profile.query.filter_by(role=role).first()

    if not profile:
        flash("Profile not found. Please choose a valid profile.", "error")
        return redirect(url_for("index"))

    if profile.role == "kid":
        session.clear()
        session["role"] = "kid"
        session["profile_name"] = profile.name
        session["profile_id"] = profile.id
        return redirect(url_for("feed"))
    elif profile.role == "parent":
        return redirect(url_for("login"))

    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    """Sign out parent admin and clear session."""
    session.clear()
    flash("Signed out successfully.", "success")
    return redirect(url_for("index"))


def get_circadian_timers():
    """Return (wind_down_hour, sleep_hour, wake_hour) for the Kid profile, defaulting to (18, 20, 6)."""
    kid = Profile.query.filter_by(role="kid").first()
    w_hour = kid.wind_down_hour if kid and kid.wind_down_hour is not None else 18
    s_hour = kid.sleep_hour if kid and kid.sleep_hour is not None else 20
    wake_hour = kid.wake_hour if kid and kid.wake_hour is not None else 6
    return w_hour, s_hour, wake_hour


@app.route("/update_timers", methods=["POST"])
@admin_required
def update_timers():

    wind_down = request.form.get("wind_down") or request.form.get("wind_down_hour")
    sleep = request.form.get("sleep") or request.form.get("sleep_hour")
    wake = request.form.get("wake_hour") or request.form.get("wake")
    watch_limit = request.form.get("watch_limit_minutes")

    kid = Profile.query.filter_by(role="kid").first()
    if not kid:
        kid = Profile(name="Child", role="kid", pin=None, wind_down_hour=18, sleep_hour=20, wake_hour=6, watch_limit_minutes=60, current_watch_time_seconds=0)
        db.session.add(kid)

    try:
        if wind_down is not None:
            kid.wind_down_hour = int(wind_down)
        if sleep is not None:
            kid.sleep_hour = int(sleep)
        if wake is not None:
            kid.wake_hour = int(wake)
        if watch_limit is not None:
            kid.watch_limit_minutes = int(watch_limit)
        db.session.commit()
        flash("Wellness settings updated successfully!", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(f"Invalid timer settings: {exc}", "error")

    return redirect(url_for("dashboard"))


@app.route("/dashboard", methods=["GET", "POST"])
@admin_required
def dashboard():

    error   = None
    success = None

    if request.method == "POST":
        channel_input = request.form.get("channel_id", "").strip()

        if not YOUTUBE_API_KEY:
            error = "No YouTube API key configured. Set YOUTUBE_API_KEY in your .env file."
        elif not channel_input:
            error = "Please enter a YouTube Channel ID."
        else:
            try:
                # Resolve uploads playlist
                playlist_id = fetch_uploads_playlist(channel_input)
                if not playlist_id:
                    error = f"Could not find channel '{channel_input}'. Check the ID and try again."
                else:
                    # Upsert channel
                    channel = Channel.query.filter_by(channel_id=channel_input).first()
                    if not channel:
                        # Fetch channel title
                        ch_url  = "https://www.googleapis.com/youtube/v3/channels"
                        ch_resp = requests.get(ch_url, params={
                            "part": "snippet", "id": channel_input, "key": YOUTUBE_API_KEY
                        }, timeout=10).json()
                        ch_title = (
                            ch_resp.get("items", [{}])[0]
                                   .get("snippet", {})
                                   .get("title", channel_input)
                        )
                        channel = Channel(channel_id=channel_input, title=ch_title)
                        db.session.add(channel)
                        db.session.flush()   # get channel.id before commit

                    # Fetch & save videos
                    raw_videos = fetch_latest_videos(playlist_id)
                    for v in raw_videos:
                        existing = Video.query.filter_by(video_id=v["video_id"]).first()
                        if not existing:
                            db.session.add(Video(
                                video_id      = v["video_id"],
                                title         = v["title"],
                                thumbnail_url = v["thumbnail_url"],
                                channel_id    = channel.id,
                            ))

                    db.session.commit()
                    return redirect(url_for("feed"))

            except Exception as exc:
                db.session.rollback()
                error = f"API error: {exc}"

    channels = Channel.query.all()
    kid_profile = Profile.query.filter_by(role="kid").first()
    return render_template("dashboard.html", error=error, success=success, channels=channels, kid_profile=kid_profile)


@app.route("/feed")
def feed():
    videos = (
        db.session.query(Video, Channel)
          .join(Channel, Video.channel_id == Channel.id)
          .order_by(Video.id.desc())
          .all()
    )
    wind_down, sleep, wake = get_circadian_timers()
    return render_template("feed.html", videos=videos, wind_down_hour=wind_down, sleep_hour=sleep, wake_hour=wake)


@app.route("/play/<video_id>")
def play(video_id):
    video = Video.query.filter_by(video_id=video_id).first_or_404()
    wind_down, sleep, wake = get_circadian_timers()
    kid = Profile.query.filter_by(role="kid").first()
    watch_limit = kid.watch_limit_minutes if kid and kid.watch_limit_minutes is not None else 60

    # Extract YouTube category ID from YouTube API response or use fallback
    category_id = None
    if YOUTUBE_API_KEY:
        try:
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet", "id": video_id, "key": YOUTUBE_API_KEY},
                timeout=5,
            )
            data = resp.json()
            items = data.get("items", [])
            if items:
                category_id = items[0].get("snippet", {}).get("categoryId")
        except Exception:
            category_id = None

    video_category = YOUTUBE_CATEGORY_MAP.get(str(category_id), "Education & Academics")

    return render_template(
        "play.html",
        video=video,
        wind_down_hour=wind_down,
        sleep_hour=sleep,
        wake_hour=wake,
        watch_limit_minutes=watch_limit,
        video_category=video_category,
    )


@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    results = []
    if q:
        results = (
            db.session.query(Video, Channel)
              .join(Channel, Video.channel_id == Channel.id)
              .filter(Video.title.ilike(f"%{q}%"))
              .order_by(Video.id.desc())
              .all()
        )
    wind_down, sleep, wake = get_circadian_timers()
    return render_template("search.html", results=results, query=q, wind_down_hour=wind_down, sleep_hour=sleep, wake_hour=wake)


@app.route("/channel/<string:channel_id>")
def channel(channel_id):
    ch = Channel.query.filter_by(channel_id=channel_id).first_or_404()
    videos = Video.query.filter_by(channel_id=ch.id).order_by(Video.id.desc()).all()
    wind_down, sleep, wake = get_circadian_timers()
    return render_template("channel.html", channel=ch, videos=videos, wind_down_hour=wind_down, sleep_hour=sleep, wake_hour=wake)


@app.route("/metrics")
@admin_required
def metrics():
    """Metrics dashboard: category breakdown of child's viewing time."""

    kid = Profile.query.filter_by(role="kid").first()
    total_watch_time = kid.current_watch_time_seconds if kid and kid.current_watch_time_seconds else 0

    category_records = CategoryMetric.query.filter_by(profile_id=kid.id).all() if kid else []
    cat_sum = sum(cm.watch_time_seconds for cm in category_records)
    effective_total = max(total_watch_time, cat_sum)

    metrics_data = []
    for cm in category_records:
        percentage = round((cm.watch_time_seconds / effective_total) * 100, 1) if effective_total > 0 else 0
        metrics_data.append({
            "category_name": cm.category_name,
            "watch_time_seconds": cm.watch_time_seconds,
            "percentage": percentage,
        })

    # Sort descending by watch time
    metrics_data.sort(key=lambda x: x["watch_time_seconds"], reverse=True)

    return render_template(
        "metrics.html",
        metrics=metrics_data,
        total_watch_time=total_watch_time,
        kid_profile=kid,
    )


# ── Watch Time API Routes ───────────────────────────────────────────────────

@app.route("/api/sync_time", methods=["POST"])
def api_sync_time():
    """Heartbeat endpoint: child player sends elapsed seconds and category to accumulate."""
    data = request.get_json(silent=True) or {}
    elapsed = int(data.get("elapsed_seconds", 0))
    category_name = data.get("category_name") or "Education & Academics"

    kid = Profile.query.filter_by(role="kid").first()
    if kid and elapsed > 0:
        kid.current_watch_time_seconds = (kid.current_watch_time_seconds or 0) + elapsed

        # Upsert category metric for this profile
        metric = CategoryMetric.query.filter_by(profile_id=kid.id, category_name=category_name).first()
        if metric:
            metric.watch_time_seconds = (metric.watch_time_seconds or 0) + elapsed
        else:
            metric = CategoryMetric(profile_id=kid.id, category_name=category_name, watch_time_seconds=elapsed)
            db.session.add(metric)

        db.session.commit()
    return jsonify({"status": "ok"}), 200


@app.route("/api/get_time", methods=["GET"])
def api_get_time():
    """Dashboard polling endpoint: returns current accumulated watch time."""
    kid = Profile.query.filter_by(role="kid").first()
    seconds = kid.current_watch_time_seconds if kid and kid.current_watch_time_seconds else 0
    limit = kid.watch_limit_minutes if kid and kid.watch_limit_minutes else 60
    return jsonify({"current_watch_time_seconds": seconds, "watch_limit_minutes": limit}), 200


@app.route("/api/notify_limit", methods=["POST"])
def api_notify_limit():
    """Send push notification via ntfy.sh when the daily watch limit is reached."""
    try:
        requests.post(
            "https://ntfy.sh/focus_stream_alerts_xyz",
            data="Alert: Your child has reached their daily screen time limit.",
            headers={
                "Title": "Time Limit Reached",
                "Priority": "urgent",
                "Tags": "warning",
            },
            timeout=10,
        )
    except Exception:
        pass  # best-effort notification
    return jsonify({"status": "notified"}), 200


@app.route("/api/reset_time", methods=["POST"])
@admin_required
def api_reset_time():
    """Reset the child's daily watch time counter (parent action)."""
    kid = Profile.query.filter_by(role="kid").first()
    if kid:
        kid.current_watch_time_seconds = 0
        db.session.commit()
    return jsonify({"status": "reset"}), 200


# ── Database Initialization & Bootstrap ─────────────────────────────────────

def init_db():
    """Ensure tables exist, migrate columns if missing, and seed initial profiles."""
    db.create_all()

    # Migrate columns if SQLite table already exists
    with db.engine.connect() as conn:
        result = conn.execute(db.text("PRAGMA table_info(profile)"))
        columns = [row[1] for row in result.fetchall()]
        if "email" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN email VARCHAR(120)"))
        if "password_hash" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN password_hash VARCHAR(256)"))
        if "wind_down_hour" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN wind_down_hour INTEGER DEFAULT 18"))
        if "sleep_hour" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN sleep_hour INTEGER DEFAULT 20"))
        if "wake_hour" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN wake_hour INTEGER DEFAULT 6"))
        if "watch_limit_minutes" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN watch_limit_minutes INTEGER DEFAULT 60"))
        if "current_watch_time_seconds" not in columns:
            conn.execute(db.text("ALTER TABLE profile ADD COLUMN current_watch_time_seconds INTEGER DEFAULT 0"))
        conn.commit()

    if not Profile.query.first():
        admin = Profile(name="Admin", role="parent", email=None, password_hash=None, pin=None)
        child = Profile(name="Child", role="kid", email=None, pin=None, wind_down_hour=18, sleep_hour=20, wake_hour=6)
        db.session.add(admin)
        db.session.add(child)
        db.session.commit()
    else:
        child = Profile.query.filter_by(role="kid").first()
        if child:
            updated = False
            if child.wind_down_hour is None:
                child.wind_down_hour = 18
                updated = True
            if child.sleep_hour is None:
                child.sleep_hour = 20
                updated = True
            if child.wake_hour is None:
                child.wake_hour = 6
                updated = True
            if updated:
                db.session.commit()

with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(debug=True)
