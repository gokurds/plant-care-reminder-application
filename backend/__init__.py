import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash


ROOT = Path(__file__).resolve().parent.parent
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
PLANT_CATEGORIES = ["Indoor", "Outdoor", "Succulent", "Herb", "Flowering", "Other"]
REMINDER_TYPES = {"watering", "fertilizer"}


def create_app(test_config=None):
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "local-development-key-change-me"),
        DATABASE=os.environ.get("PLANT_CARE_DATABASE", str(ROOT / "database" / "plants.db")),
        UPLOAD_FOLDER=str(ROOT / "static" / "uploads"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)

    app.add_template_filter(plant_emoji, "plant_emoji")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    @app.before_request
    def protect_forms():
        if request.method == "POST":
            submitted = request.form.get("csrf_token", "")
            expected = session.get("_csrf_token", "")
            if not expected or not secrets.compare_digest(submitted, expected):
                abort(400, description="The form expired. Please reload the page and try again.")

    @app.context_processor
    def template_helpers():
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return {
            "csrf_token": session["_csrf_token"],
            "current_user": get_user(),
            "plant_categories": PLANT_CATEGORIES,
        }

    def login_required(view):
        @wraps(view)
        def wrapped_view(**kwargs):
            if get_user() is None:
                flash("Please log in to continue.", "info")
                return redirect(url_for("login"))
            return view(**kwargs)

        return wrapped_view

    @app.route("/")
    def home():
        return render_template("home.html")

    @app.route("/register", methods=("GET", "POST"))
    def register():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            name = request.form.get("name", "").strip()
            password = request.form.get("password", "")
            error = validate_registration(name, email, password)
            if error:
                flash(error, "error")
            elif get_db().execute("SELECT id FROM Users WHERE email = ?", (email,)).fetchone():
                flash("An account with that email already exists.", "error")
            else:
                get_db().execute(
                    "INSERT INTO Users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, generate_password_hash(password)),
                )
                get_db().commit()
                flash("Your account is ready. Please log in.", "success")
                return redirect(url_for("login"))
        return render_template("auth.html", page_title="Create account", form_action="register")

    @app.route("/login", methods=("GET", "POST"))
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = get_db().execute(
                "SELECT * FROM Users WHERE email = ?", (email,)
            ).fetchone()
            if user is None or not check_password_hash(user["password_hash"], password):
                flash("Email or password is incorrect.", "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                flash("Welcome back, {}!".format(user["name"]), "success")
                return redirect(url_for("dashboard"))
        return render_template("auth.html", page_title="Welcome back", form_action="login")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("You have been logged out.", "info")
        return redirect(url_for("home"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        user_id = session["user_id"]
        db = get_db()
        now = local_now()
        metrics = {
            "total_plants": db.execute(
                "SELECT COUNT(*) FROM Plants WHERE user_id = ?", (user_id,)
            ).fetchone()[0],
            "watered_today": db.execute(
                """SELECT COUNT(DISTINCT plant_id) FROM Watering_History
                   WHERE user_id = ? AND completed_at >= ?""",
                (user_id, now[:10] + "T00:00"),
            ).fetchone()[0],
            "pending_watering": db.execute(
                """SELECT COUNT(*) FROM Reminders r JOIN Plants p ON p.id = r.plant_id
                   WHERE r.user_id = ? AND p.user_id = ? AND r.reminder_type = 'watering'
                   AND r.status = 'pending'""",
                (user_id, user_id),
            ).fetchone()[0],
            "upcoming_fertilizer": db.execute(
                """SELECT COUNT(*) FROM Reminders
                   WHERE user_id = ? AND reminder_type = 'fertilizer' AND status = 'pending'
                   AND due_at >= ? AND due_at <= ?""",
                (user_id, now, (datetime.now() + timedelta(days=7)).isoformat(timespec="minutes")),
            ).fetchone()[0],
        }
        reminders = db.execute(
            """SELECT r.*, p.name AS plant_name, p.image_filename
               FROM Reminders r JOIN Plants p ON p.id = r.plant_id
               WHERE r.user_id = ? AND p.user_id = ? AND r.status = 'pending'
               ORDER BY r.due_at LIMIT 8""",
            (user_id, user_id),
        ).fetchall()
        plants = db.execute(
            "SELECT * FROM Plants WHERE user_id = ? ORDER BY created_at DESC LIMIT 3",
            (user_id,),
        ).fetchall()
        return render_template(
            "dashboard.html",
            metrics=metrics,
            reminders=reminders,
            plants=plants,
            now=now,
        )

    @app.route("/plants")
    @login_required
    def plants():
        items = get_db().execute(
            "SELECT * FROM Plants WHERE user_id = ? ORDER BY name",
            (session["user_id"],),
        ).fetchall()
        return render_template("plants.html", plants=items)

    @app.route("/plants/add", methods=("GET", "POST"))
    @login_required
    def add_plant():
        if request.method == "POST":
            form = plant_form_data()
            error = validate_plant(form)
            if error:
                flash(error, "error")
                return render_template("plant_form.html", plant=None, form=form)
            image_filename, image_error = save_uploaded_image()
            if image_error:
                flash(image_error, "error")
                return render_template("plant_form.html", plant=None, form=form)
            db = get_db()
            cursor = db.execute(
                """INSERT INTO Plants
                   (user_id, name, category, image_filename, watering_frequency,
                    description, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    session["user_id"],
                    form["name"],
                    form["category"],
                    image_filename,
                    int(form["watering_frequency"]),
                    form["description"],
                    local_now(),
                ),
            )
            db.execute(
                """INSERT INTO Reminders
                   (user_id, plant_id, reminder_type, due_at, status, created_at)
                   VALUES (?, ?, 'watering', ?, 'pending', ?)""",
                (session["user_id"], cursor.lastrowid, form["first_watering"], local_now()),
            )
            db.commit()
            flash("Plant added and its first watering reminder was scheduled.", "success")
            return redirect(url_for("plants"))
        return render_template("plant_form.html", plant=None, form=default_plant_form())

    @app.route("/plants/<int:plant_id>")
    @login_required
    def plant_detail(plant_id):
        plant = get_owned_plant(plant_id)
        reminders = get_db().execute(
            """SELECT * FROM Reminders WHERE plant_id = ? AND user_id = ?
               ORDER BY due_at DESC LIMIT 12""",
            (plant_id, session["user_id"]),
        ).fetchall()
        history = get_db().execute(
            """SELECT * FROM Watering_History WHERE plant_id = ? AND user_id = ?
               ORDER BY completed_at DESC LIMIT 10""",
            (plant_id, session["user_id"]),
        ).fetchall()
        return render_template("plant_detail.html", plant=plant, reminders=reminders, history=history)

    @app.route("/plants/<int:plant_id>/edit", methods=("GET", "POST"))
    @login_required
    def edit_plant(plant_id):
        plant = get_owned_plant(plant_id)
        if request.method == "POST":
            form = plant_form_data()
            error = validate_plant(form, require_first_watering=False)
            if error:
                flash(error, "error")
                return render_template("plant_form.html", plant=plant, form=form)
            new_image, image_error = save_uploaded_image()
            if image_error:
                flash(image_error, "error")
                return render_template("plant_form.html", plant=plant, form=form)
            image_filename = new_image or plant["image_filename"]
            get_db().execute(
                """UPDATE Plants SET name = ?, category = ?, image_filename = ?,
                   watering_frequency = ?, description = ? WHERE id = ? AND user_id = ?""",
                (
                    form["name"],
                    form["category"],
                    image_filename,
                    int(form["watering_frequency"]),
                    form["description"],
                    plant_id,
                    session["user_id"],
                ),
            )
            get_db().commit()
            if new_image and plant["image_filename"]:
                remove_uploaded_image(plant["image_filename"])
            flash("Plant information updated.", "success")
            return redirect(url_for("plant_detail", plant_id=plant_id))
        form = dict(plant)
        form["first_watering"] = ""
        return render_template("plant_form.html", plant=plant, form=form)

    @app.post("/plants/<int:plant_id>/delete")
    @login_required
    def delete_plant(plant_id):
        plant = get_owned_plant(plant_id)
        get_db().execute(
            "DELETE FROM Plants WHERE id = ? AND user_id = ?", (plant_id, session["user_id"])
        )
        get_db().commit()
        if plant["image_filename"]:
            remove_uploaded_image(plant["image_filename"])
        flash("{} was removed.".format(plant["name"]), "success")
        return redirect(url_for("plants"))

    @app.route("/reminders")
    @login_required
    def reminders():
        db = get_db()
        user_id = session["user_id"]
        plants = db.execute(
            "SELECT id, name FROM Plants WHERE user_id = ? ORDER BY name", (user_id,)
        ).fetchall()
        items = db.execute(
            """SELECT r.*, p.name AS plant_name FROM Reminders r
               JOIN Plants p ON p.id = r.plant_id
               WHERE r.user_id = ? AND p.user_id = ?
               ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.due_at DESC""",
            (user_id, user_id),
        ).fetchall()
        return render_template("reminders.html", reminders=items, plants=plants, now=local_now())

    @app.post("/reminders/add")
    @login_required
    def add_reminder():
        kind = request.form.get("reminder_type", "")
        due_at = parse_datetime(request.form.get("due_at", ""))
        plant_id = request.form.get("plant_id", "")
        plant = None
        if plant_id.isdigit():
            plant = get_db().execute(
                "SELECT id FROM Plants WHERE id = ? AND user_id = ?",
                (int(plant_id), session["user_id"]),
            ).fetchone()
        if kind not in REMINDER_TYPES or due_at is None or plant is None:
            flash("Choose one of your plants, a reminder type, and a valid date and time.", "error")
        else:
            get_db().execute(
                """INSERT INTO Reminders
                   (user_id, plant_id, reminder_type, due_at, status, created_at)
                   VALUES (?, ?, ?, ?, 'pending', ?)""",
                (session["user_id"], plant["id"], kind, due_at, local_now()),
            )
            get_db().commit()
            flash("Reminder added.", "success")
        return redirect(url_for("reminders"))

    @app.post("/reminders/<int:reminder_id>/complete")
    @login_required
    def complete_reminder(reminder_id):
        db = get_db()
        reminder = db.execute(
            """SELECT r.*, p.watering_frequency FROM Reminders r
               JOIN Plants p ON p.id = r.plant_id
               WHERE r.id = ? AND r.user_id = ? AND p.user_id = ?""",
            (reminder_id, session["user_id"], session["user_id"]),
        ).fetchone()
        if reminder is None:
            abort(404)
        if reminder["status"] == "completed":
            flash("That reminder is already complete.", "info")
            return redirect(url_for("reminders"))
        completed_at = local_now()
        db.execute(
            "UPDATE Reminders SET status = 'completed', completed_at = ? WHERE id = ?",
            (completed_at, reminder_id),
        )
        if reminder["reminder_type"] == "watering":
            db.execute(
                """INSERT INTO Watering_History
                   (user_id, plant_id, reminder_id, completed_at)
                   VALUES (?, ?, ?, ?)""",
                (session["user_id"], reminder["plant_id"], reminder_id, completed_at),
            )
            next_due = datetime.now() + timedelta(days=reminder["watering_frequency"])
            db.execute(
                """INSERT INTO Reminders
                   (user_id, plant_id, reminder_type, due_at, status, created_at)
                   VALUES (?, ?, 'watering', ?, 'pending', ?)""",
                (
                    session["user_id"],
                    reminder["plant_id"],
                    next_due.isoformat(timespec="minutes"),
                    completed_at,
                ),
            )
        db.commit()
        flash("Watering recorded and the next date scheduled." if reminder["reminder_type"] == "watering"
              else "Fertilizer task marked complete.", "success")
        return redirect(url_for("reminders"))

    @app.route("/tips")
    @login_required
    def tips():
        return render_template("tips.html")

    @app.errorhandler(RequestEntityTooLarge)
    def upload_too_large(_error):
        flash("Images must be 5 MB or smaller.", "error")
        return redirect(url_for("add_plant"))

    @app.errorhandler(400)
    def bad_request(error):
        return render_template(
            "error.html",
            code=400,
            title="Bad request",
            message=getattr(error, "description", "Please check your form and try again."),
        ), 400

    @app.errorhandler(404)
    def not_found(_error):
        return render_template(
            "error.html",
            code=404,
            title="Not found",
            message="That page or plant could not be found.",
        ), 404

    @app.cli.command("seed-demo")
    def seed_demo():
        """Create a demo account and sample plants (demo@example.com / plantdemo123)."""
        db = get_db()
        email = "demo@example.com"
        user = db.execute("SELECT id FROM Users WHERE email = ?", (email,)).fetchone()
        if user:
            print("Demo account already exists: demo@example.com / plantdemo123")
            return
        cursor = db.execute(
            "INSERT INTO Users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Plant Care Demo", email, generate_password_hash("plantdemo123")),
        )
        user_id = cursor.lastrowid
        samples = [
            ("Monstera", "Indoor", 7, "A leafy tropical plant. Keep it in bright, indirect light."),
            ("Snake Plant", "Succulent", 14, "A hardy plant that prefers infrequent watering."),
            ("Basil", "Herb", 3, "A kitchen herb that enjoys sunshine and evenly moist soil."),
        ]
        for index, (name, category, frequency, description) in enumerate(samples):
            plant_cursor = db.execute(
                """INSERT INTO Plants
                   (user_id, name, category, watering_frequency, description, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, name, category, frequency, description, local_now()),
            )
            due = datetime.now() + timedelta(days=index - 1)
            db.execute(
                """INSERT INTO Reminders
                   (user_id, plant_id, reminder_type, due_at, status, created_at)
                   VALUES (?, ?, 'watering', ?, 'pending', ?)""",
                (
                    user_id,
                    plant_cursor.lastrowid,
                    due.isoformat(timespec="minutes"),
                    local_now(),
                ),
            )
            if index == 0:
                fertilizer_due = datetime.now() + timedelta(days=4)
                db.execute(
                    """INSERT INTO Reminders
                       (user_id, plant_id, reminder_type, due_at, status, created_at)
                       VALUES (?, ?, 'fertilizer', ?, 'pending', ?)""",
                    (
                        user_id,
                        plant_cursor.lastrowid,
                        fertilizer_due.isoformat(timespec="minutes"),
                        local_now(),
                    ),
                )
        db.commit()
        print("Demo account created: demo@example.com / plantdemo123")

    return app


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def init_db():
    db = get_db()
    schema_path = ROOT / "database" / "schema.sql"
    db.executescript(schema_path.read_text(encoding="utf-8"))
    db.commit()


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_user():
    user_id = session.get("user_id")
    if user_id is None:
        return None
    if "user" not in g:
        g.user = get_db().execute("SELECT * FROM Users WHERE id = ?", (user_id,)).fetchone()
    return g.user


def get_owned_plant(plant_id):
    plant = get_db().execute(
        "SELECT * FROM Plants WHERE id = ? AND user_id = ?",
        (plant_id, session["user_id"]),
    ).fetchone()
    if plant is None:
        abort(404)
    return plant


def local_now():
    return datetime.now().isoformat(timespec="minutes")


def parse_datetime(value):
    try:
        return datetime.fromisoformat(value).isoformat(timespec="minutes")
    except (TypeError, ValueError):
        return None


def validate_registration(name, email, password):
    if not name or len(name) > 80:
        return "Enter your name (up to 80 characters)."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return "Enter a valid email address."
    if len(password) < 8:
        return "Choose a password with at least 8 characters."
    return None


def default_plant_form():
    return {
        "name": "",
        "category": "Indoor",
        "watering_frequency": 7,
        "description": "",
        "first_watering": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
    }


def plant_form_data():
    return {
        "name": request.form.get("name", "").strip(),
        "category": request.form.get("category", ""),
        "watering_frequency": request.form.get("watering_frequency", ""),
        "description": request.form.get("description", "").strip(),
        "first_watering": request.form.get("first_watering", ""),
    }


def validate_plant(form, require_first_watering=True):
    if not form["name"] or len(form["name"]) > 100:
        return "Enter a plant name (up to 100 characters)."
    if form["category"] not in PLANT_CATEGORIES:
        return "Choose a valid plant category."
    try:
        frequency = int(form["watering_frequency"])
    except (TypeError, ValueError):
        return "Watering frequency must be a whole number from 1 to 365 days."
    if not 1 <= frequency <= 365:
        return "Watering frequency must be between 1 and 365 days."
    if len(form["description"]) > 1000:
        return "Description must be 1000 characters or fewer."
    if require_first_watering and parse_datetime(form["first_watering"]) is None:
        return "Choose a valid date and time for the first watering."
    if require_first_watering:
        form["first_watering"] = parse_datetime(form["first_watering"])
    return None


def save_uploaded_image():
    image = request.files.get("image")
    if image is None or not image.filename:
        return None, None
    filename = secure_filename(image.filename)
    if "." not in filename or filename.rsplit(".", 1)[1].lower() not in ALLOWED_IMAGE_EXTENSIONS:
        return None, "Use a PNG, JPG, JPEG, GIF, or WEBP image."
    extension = filename.rsplit(".", 1)[1].lower()
    stored_name = "{}.{}".format(uuid.uuid4().hex, extension)
    image.save(Path(get_upload_folder()) / stored_name)
    return stored_name, None


def get_upload_folder():
    from flask import current_app

    return current_app.config["UPLOAD_FOLDER"]


def remove_uploaded_image(filename):
    path = Path(get_upload_folder()) / Path(filename).name
    if path.exists():
        path.unlink()


def plant_emoji(category):
    return {
        "Indoor": "🪴",
        "Outdoor": "🌳",
        "Succulent": "🌵",
        "Herb": "🌿",
        "Flowering": "🌷",
        "Other": "🌱",
    }.get(category, "🌱")
