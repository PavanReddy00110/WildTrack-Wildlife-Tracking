import os
import csv
import io
import time
import threading
import sqlite3
from datetime import datetime, timezone
from functools import wraps

import serial
from serial.tools import list_ports
from flask import (
    Flask, render_template, request, redirect, url_for, flash,
    session, jsonify, abort, Response
)
from werkzeug.security import generate_password_hash, check_password_hash
import folium

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "wildlife_tracking.db"))
SERIAL_PORT = os.environ.get("SERIAL_PORT", "COM3")
BAUD_RATE = int(os.environ.get("BAUD_RATE", "9600"))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-before-deployment")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

serial_lock = threading.Lock()
latest_lock = threading.Lock()
latest_reading = {
    "latitude": 0.0, "longitude": 0.0, "movement": 0,
    "geofencing": 0, "voltage": 0.0, "battery_percentage": 0,
    "gps_valid": False, "connected": False, "received_at": None,
    "raw": None, "error": "Serial reader has not connected yet."
}
serial_thread_started = False
active_tracking_lock = threading.Lock()
active_tracking_session_id = None


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tracking_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS tracking_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tracking_session_id INTEGER NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            gps_valid INTEGER NOT NULL,
            movement INTEGER NOT NULL,
            geofencing INTEGER NOT NULL,
            voltage REAL NOT NULL,
            battery_percentage INTEGER NOT NULL,
            received_at TEXT NOT NULL,
            raw_line TEXT,
            FOREIGN KEY(tracking_session_id) REFERENCES tracking_sessions(id)
        );
        CREATE INDEX IF NOT EXISTS idx_records_session_time
        ON tracking_records(tracking_session_id, received_at);
        """)
        db.commit()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def parse_serial_line(line):
    """Accept six fields, or seven when firmware sends a trailing comma."""
    cleaned = line.strip()
    if not cleaned:
        return None
    parts = [part.strip() for part in cleaned.split(",")]
    if parts and parts[-1] == "":
        parts.pop()
    if len(parts) != 6:
        return None
    try:
        lat = float(parts[0])
        lon = float(parts[1])
        movement = int(float(parts[2]))
        geofence = int(float(parts[3]))
        voltage = float(parts[4])
        battery = int(float(parts[5]))
    except (TypeError, ValueError):
        return None

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    movement = 1 if movement == 1 else 0
    geofence = geofence if geofence in (0, 2, 3) else 0
    battery = max(0, min(100, battery))
    gps_valid = not (lat == 0.0 and lon == 0.0)
    return {
        "latitude": lat, "longitude": lon, "movement": movement,
        "geofencing": geofence, "voltage": voltage,
        "battery_percentage": battery, "gps_valid": gps_valid,
        "raw": cleaned
    }


def save_reading(reading):
    with active_tracking_lock:
        tracking_id = active_tracking_session_id
    if tracking_id is None:
        return
    timestamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    try:
        with get_db() as db:
            db.execute("""
                INSERT INTO tracking_records
                (tracking_session_id, latitude, longitude, gps_valid, movement,
                 geofencing, voltage, battery_percentage, received_at, raw_line)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tracking_id, reading["latitude"], reading["longitude"],
                int(reading["gps_valid"]), reading["movement"],
                reading["geofencing"], reading["voltage"],
                reading["battery_percentage"], timestamp, reading["raw"]
            ))
            db.commit()
    except sqlite3.Error as exc:
        app.logger.error("Could not save tracking record: %s", exc)


def serial_reader():
    global latest_reading
    while True:
        try:
            with serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1) as ser:
                with latest_lock:
                    latest_reading["connected"] = True
                    latest_reading["error"] = None
                app.logger.info("Connected to serial port %s at %s baud", SERIAL_PORT, BAUD_RATE)
                while True:
                    raw = ser.readline()
                    if not raw:
                        continue
                    line = raw.decode("utf-8", errors="ignore").strip()
                    parsed = parse_serial_line(line)
                    if parsed is None:
                        continue
                    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
                    parsed.update({
                        "connected": True,
                        "received_at": timestamp,
                        "error": None
                    })
                    with latest_lock:
                        latest_reading = parsed.copy()
                    save_reading(parsed)
        except (serial.SerialException, OSError) as exc:
            with latest_lock:
                latest_reading["connected"] = False
                latest_reading["error"] = str(exc)
            time.sleep(3)
        except Exception as exc:
            app.logger.exception("Unexpected serial-reader error: %s", exc)
            with latest_lock:
                latest_reading["connected"] = False
                latest_reading["error"] = str(exc)
            time.sleep(3)


def start_serial_thread():
    global serial_thread_started
    if not serial_thread_started:
        thread = threading.Thread(target=serial_reader, daemon=True, name="wildlife-serial-reader")
        thread.start()
        serial_thread_started = True


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not username or not email or not password:
            flash("Please complete all fields.", "error")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        else:
            try:
                with get_db() as db:
                    db.execute(
                        "INSERT INTO users(username,email,password_hash,created_at) VALUES(?,?,?,?)",
                        (username, email, generate_password_hash(password),
                         datetime.now().astimezone().isoformat(timespec="seconds"))
                    )
                    db.commit()
                flash("Account created. You can now sign in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That username or email is already registered.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("identity", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute(
                "SELECT * FROM users WHERE lower(username)=? OR email=?",
                (identity, identity)
            ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("Invalid username/email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    with get_db() as db:
        sessions = db.execute("""
            SELECT s.*, COUNT(r.id) AS record_count,
                   SUM(r.gps_valid) AS gps_count
            FROM tracking_sessions s
            LEFT JOIN tracking_records r ON r.tracking_session_id=s.id
            WHERE s.user_id=?
            GROUP BY s.id
            ORDER BY s.id DESC
        """, (session["user_id"],)).fetchall()
        total_records = db.execute("""
            SELECT COUNT(*) FROM tracking_records r
            JOIN tracking_sessions s ON s.id=r.tracking_session_id
            WHERE s.user_id=?
        """, (session["user_id"],)).fetchone()[0]
        total_sessions = len(sessions)
    return render_template(
        "dashboard.html", sessions=sessions,
        total_records=total_records, total_sessions=total_sessions
    )


@app.route("/tracking/<int:tracking_id>/map")
@login_required
def tracking_map(tracking_id):
    with get_db() as db:
        track = db.execute(
            "SELECT * FROM tracking_sessions WHERE id=? AND user_id=?",
            (tracking_id, session["user_id"])
        ).fetchone()
        if not track:
            abort(404)
        records = db.execute("""
            SELECT * FROM tracking_records
            WHERE tracking_session_id=? AND gps_valid=1
            ORDER BY received_at
        """, (tracking_id,)).fetchall()

    if records:
        center = [records[-1]["latitude"], records[-1]["longitude"]]
        fmap = folium.Map(location=center, zoom_start=15, control_scale=True)
        coords = [[r["latitude"], r["longitude"]] for r in records]
        folium.PolyLine(coords, color="#2563eb", weight=4, opacity=0.8).add_to(fmap)
        folium.Marker(coords[0], tooltip="First recorded GPS position",
                      icon=folium.Icon(color="green", icon="play")).add_to(fmap)
        folium.Marker(coords[-1], tooltip="Latest recorded GPS position",
                      icon=folium.Icon(color="red", icon="flag")).add_to(fmap)
        for i, point in enumerate(coords):
            if i % max(1, len(coords)//30) == 0:
                folium.CircleMarker(point, radius=4, color="#1d4ed8",
                                    fill=True, fill_opacity=0.8,
                                    tooltip=f"GPS point {i+1}").add_to(fmap)
        if len(coords) > 1:
            fmap.fit_bounds(coords)
    else:
        fmap = folium.Map(location=[20.5937, 78.9629], zoom_start=5)
        folium.Marker([20.5937, 78.9629],
                      tooltip="No valid GPS coordinates recorded for this session").add_to(fmap)
    return render_template("tracking_map.html", map_html=fmap._repr_html_(),
                           track=track, gps_points=len(records))


@app.route("/live")
@login_required
def live():
    return render_template("live.html", serial_port=SERIAL_PORT, baud_rate=BAUD_RATE)


@app.post("/api/tracking/start")
@login_required
def start_tracking():
    global active_tracking_session_id
    with active_tracking_lock:
        if active_tracking_session_id is not None:
            with get_db() as db:
                existing = db.execute(
                    "SELECT user_id FROM tracking_sessions WHERE id=?",
                    (active_tracking_session_id,)
                ).fetchone()
                if existing and existing["user_id"] == session["user_id"]:
                    return jsonify({"ok": True, "session_id": active_tracking_session_id,
                                    "message": "Tracking is already active."})
                return jsonify({"ok": False,
                                "message": "Another user's tracking session is active on this device."}), 409
        started = datetime.now().astimezone().isoformat(timespec="seconds")
        with get_db() as db:
            cur = db.execute(
                "INSERT INTO tracking_sessions(user_id,started_at) VALUES(?,?)",
                (session["user_id"], started)
            )
            active_tracking_session_id = cur.lastrowid
            db.commit()
        return jsonify({"ok": True, "session_id": active_tracking_session_id})


@app.post("/api/tracking/stop")
@login_required
def stop_tracking():
    global active_tracking_session_id
    with active_tracking_lock:
        if active_tracking_session_id is None:
            return jsonify({"ok": True, "message": "No active session."})
        with get_db() as db:
            owner = db.execute(
                "SELECT user_id FROM tracking_sessions WHERE id=?",
                (active_tracking_session_id,)
            ).fetchone()
            if not owner or owner["user_id"] != session["user_id"]:
                return jsonify({"ok": False, "message": "This session belongs to another user."}), 403
            db.execute(
                "UPDATE tracking_sessions SET ended_at=? WHERE id=?",
                (datetime.now().astimezone().isoformat(timespec="seconds"),
                 active_tracking_session_id)
            )
            db.commit()
        active_tracking_session_id = None
    return jsonify({"ok": True, "message": "Tracking session saved."})


@app.get("/api/latest")
@login_required
def api_latest():
    with latest_lock:
        data = latest_reading.copy()
    with active_tracking_lock:
        data["tracking_active"] = active_tracking_session_id is not None
        data["tracking_session_id"] = active_tracking_session_id
    return jsonify(data)


@app.post("/api/browser-location")
@login_required
def browser_location():
    # Deliberately not saved as an animal GPS record.
    body = request.get_json(silent=True) or {}
    try:
        lat, lon = float(body["latitude"]), float(body["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        return jsonify({"ok": False, "message": "Invalid browser coordinates."}), 400
    return jsonify({"ok": True, "latitude": lat, "longitude": lon,
                    "label": "Browser location only — not the animal's GPS position."})


@app.get("/tracking/<int:tracking_id>/export.csv")
@login_required
def export_csv(tracking_id):
    with get_db() as db:
        track = db.execute(
            "SELECT id FROM tracking_sessions WHERE id=? AND user_id=?",
            (tracking_id, session["user_id"])
        ).fetchone()
        if not track:
            abort(404)
        rows = db.execute("""
            SELECT received_at,latitude,longitude,gps_valid,movement,geofencing,
                   voltage,battery_percentage
            FROM tracking_records WHERE tracking_session_id=?
            ORDER BY received_at
        """, (tracking_id,)).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["received_at", "latitude", "longitude", "gps_valid",
                     "movement", "geofencing", "voltage", "battery_percentage"])
    writer.writerows([tuple(r) for r in rows])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition":
                             f"attachment; filename=wildlife_tracking_{tracking_id}.csv"})


@app.get("/api/serial-ports")
@login_required
def serial_ports():
    return jsonify([{"device": p.device, "description": p.description}
                    for p in list_ports.comports()])


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html"), 404


init_db()
start_serial_thread()

if __name__ == "__main__":
    # use_reloader=False prevents a second serial-reader thread in Flask debug mode
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("FLASK_DEBUG", "0") == "1", use_reloader=False)
