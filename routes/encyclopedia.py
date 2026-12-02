import json
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, abort
from config import Config
from database import get_db_connection
from routes.auth import login_required, ensure_user_progress
from services.nasa_service import get_daily_apod, get_topic_nasa_images

encyclopedia_bp = Blueprint("encyclopedia", __name__, url_prefix="/topics")


@encyclopedia_bp.route("/")
def topics():
    conn = get_db_connection()
    try:
        all_topics = conn.execute("SELECT * FROM topics ORDER BY id ASC").fetchall()

        progress_map = {}
        if "user_id" in session:
            ensure_user_progress(conn, session["user_id"])
            rows = conn.execute(
                "SELECT * FROM user_topic_progress WHERE user_id = ?",
                (session["user_id"],),
            ).fetchall()
            for r in rows:
                read_count = int(r["beginner_read"]) + int(r["intermediate_read"]) + int(r["advanced_read"])
                progress_map[r["topic_id"]] = {
                    "unlocked_level": r["unlocked_level"],
                    "read_count": read_count,
                }
    finally:
        conn.close()

    apod = get_daily_apod()
    return render_template(
        "encyclopedia/topics.html",
        topics=all_topics,
        progress_map=progress_map,
        apod=apod,
    )


@encyclopedia_bp.route("/<slug>")
def topic_detail(slug):
    level = request.args.get("level", "Beginner")
    if level not in Config.DIFFICULTY_ORDER:
        level = "Beginner"

    conn = get_db_connection()
    try:
        topic = conn.execute("SELECT * FROM topics WHERE slug = ?", (slug,)).fetchone()
        if not topic:
            abort(404)

        article = conn.execute(
            "SELECT * FROM articles WHERE topic_id = ? AND difficulty = ?",
            (topic["id"], level),
        ).fetchone()
        if not article:
            abort(404)

        key_facts = json.loads(article["key_facts"])
        paragraphs = [p.strip() for p in article["content"].split("\n\n") if p.strip()]

        user_progress = None
        is_current_read = False
        unlocked_index = 0  # Beginner index

        if "user_id" in session:
            ensure_user_progress(conn, session["user_id"])
            user_progress = conn.execute(
                "SELECT * FROM user_topic_progress WHERE user_id = ? AND topic_id = ?",
                (session["user_id"], topic["id"]),
            ).fetchone()

            if user_progress:
                unlocked_index = Config.DIFFICULTY_ORDER.index(user_progress["unlocked_level"])
                read_col = f"{level.lower()}_read"
                is_current_read = bool(user_progress[read_col])
    finally:
        conn.close()

    nasa_images = get_topic_nasa_images(topic["slug"], topic["nasa_query"], limit=4)
    current_level_index = Config.DIFFICULTY_ORDER.index(level)
    is_quiz_unlocked = current_level_index <= unlocked_index

    return render_template(
        "encyclopedia/article.html",
        topic=topic,
        article=article,
        paragraphs=paragraphs,
        key_facts=key_facts,
        current_level=level,
        levels=Config.DIFFICULTY_ORDER,
        user_progress=user_progress,
        is_current_read=is_current_read,
        is_quiz_unlocked=is_quiz_unlocked,
        nasa_images=nasa_images,
    )


@encyclopedia_bp.route("/<slug>/mark-read", methods=["POST"])
@login_required
def mark_read(slug):
    level = request.form.get("difficulty", "Beginner")
    if level not in Config.DIFFICULTY_ORDER:
        level = "Beginner"

    col_map = {
        "Beginner": "beginner_read",
        "Intermediate": "intermediate_read",
        "Advanced": "advanced_read",
    }
    target_col = col_map[level]

    conn = get_db_connection()
    try:
        topic = conn.execute("SELECT id, name FROM topics WHERE slug = ?", (slug,)).fetchone()
        if not topic:
            abort(404)

        ensure_user_progress(conn, session["user_id"])
        conn.execute(
            f"UPDATE user_topic_progress SET {target_col} = 1 WHERE user_id = ? AND topic_id = ?",
            (session["user_id"], topic["id"]),
        )
        conn.commit()
        flash(f"Marked {topic['name']} ({level}) lesson as completed!", "success")
    finally:
        conn.close()

    return redirect(url_for("encyclopedia.topic_detail", slug=slug, level=level))