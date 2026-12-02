from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db_connection

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def login_required(view):
    """Decorator to protect pages that require a logged-in user."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this mission control area.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped_view


def ensure_user_progress(conn, user_id):
    """Guarantees the user has a progress row (starting at Beginner) for every topic."""
    topics = conn.execute("SELECT id FROM topics").fetchall()
    for topic in topics:
        conn.execute(
            """
            INSERT OR IGNORE INTO user_topic_progress (user_id, topic_id, unlocked_level)
            VALUES (?, ?, 'Beginner')
            """,
            (user_id, topic["id"]),
        )
    conn.commit()


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Basic validation
        if len(username) < 3:
            flash("Username must be at least 3 characters long.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if "@" not in email or "." not in email:
            flash("Please enter a valid email address.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/register.html", username=username, email=email)

        conn = get_db_connection()
        try:
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?",
                (username, email),
            ).fetchone()

            if existing:
                flash("An account with that username or email already exists.", "error")
                return render_template("auth/register.html", username=username, email=email)

            password_hash = generate_password_hash(password)
            cursor = conn.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                (username, email, password_hash),
            )
            conn.commit()

            new_user_id = cursor.lastrowid
            ensure_user_progress(conn, new_user_id)

            # Log user in right away
            session.clear()
            session["user_id"] = new_user_id
            session["username"] = username

            flash(f"Welcome aboard, {username}! Your Stellar Archive journey begins now.", "success")
            return redirect(url_for("index"))
        finally:
            conn.close()

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Please enter both your username/email and password.", "error")
            return render_template("auth/login.html", identifier=identifier)

        conn = get_db_connection()
        try:
            user = conn.execute(
                "SELECT * FROM users WHERE username = ? OR email = ?",
                (identifier, identifier.lower()),
            ).fetchone()

            if user is None or not check_password_hash(user["password_hash"], password):
                flash("Invalid username/email or password.", "error")
                return render_template("auth/login.html", identifier=identifier)

            ensure_user_progress(conn, user["id"])

            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]

            flash(f"Welcome back, Explorer {user['username']}!", "success")

            next_page = request.args.get("next")
            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)
            return redirect(url_for("index"))
        finally:
            conn.close()

    return render_template("auth/login.html")


@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("You have logged out safely. See you among the stars!", "info")
    return redirect(url_for("index"))