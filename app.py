import os
from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
import requests

load_dotenv()  # Load variables from .env into the environment
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///focus_stream.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# ── Models ──────────────────────────────────────────────────────────────────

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

@app.route("/", methods=["GET", "POST"])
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
    return render_template("dashboard.html", error=error, success=success, channels=channels)


@app.route("/feed")
def feed():
    videos = (
        db.session.query(Video, Channel)
          .join(Channel, Video.channel_id == Channel.id)
          .order_by(Video.id.desc())
          .all()
    )
    return render_template("feed.html", videos=videos)


@app.route("/play/<video_id>")
def play(video_id):
    video = Video.query.filter_by(video_id=video_id).first_or_404()
    return render_template("play.html", video=video)


# ── Bootstrap DB & run ───────────────────────────────────────────────────────

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)
