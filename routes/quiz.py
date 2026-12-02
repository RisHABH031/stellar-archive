from flask import Blueprint, render_template, request, redirect, url_for, session, flash, abort, jsonify
from services.ai_service import explain_wrong_answer
from config import Config
from database import get_db_connection
from routes.auth import login_required, ensure_user_progress
from services.quiz_service import (
    is_level_unlocked,
    create_quiz_attempt,
    get_remaining_seconds,
    grade_quiz_attempt,
)

quiz_bp = Blueprint("quiz", __name__, url_prefix="/quiz")


@quiz_bp.route("/")
@login_required
def hub():
    preselect_topic = request.args.get("topic", "planets")
    preselect_level = request.args.get("level", "Beginner")
    if preselect_level not in Config.DIFFICULTY_ORDER:
        preselect_level = "Beginner"

    conn = get_db_connection()
    try:
        ensure_user_progress(conn, session["user_id"])
        topics = conn.execute("SELECT * FROM topics ORDER BY id ASC").fetchall()

        progress_rows = conn.execute(
            "SELECT * FROM user_topic_progress WHERE user_id = ?",
            (session["user_id"],),
        ).fetchall()
        unlocked_map = {r["topic_id"]: r["unlocked_level"] for r in progress_rows}

        # Best assessment score per topic & difficulty
        best_rows = conn.execute(
            """
            SELECT topic_id, difficulty, MAX(percentage) AS best_pct
            FROM quiz_attempts
            WHERE user_id = ? AND status = 'completed' AND mode = 'assessment'
            GROUP BY topic_id, difficulty
            """,
            (session["user_id"],),
        ).fetchall()
        best_map = {(r["topic_id"], r["difficulty"]): r["best_pct"] for r in best_rows}

        # Check if user has an unfinished quiz
        active_attempt = conn.execute(
            """
            SELECT qa.id, qa.difficulty, qa.mode, t.name AS topic_name
            FROM quiz_attempts qa
            JOIN topics t ON qa.topic_id = t.id
            WHERE qa.user_id = ? AND qa.status = 'in_progress'
            ORDER BY qa.id DESC
            LIMIT 1
            """,
            (session["user_id"],),
        ).fetchone()
    finally:
        conn.close()

    return render_template(
        "quiz/hub.html",
        topics=topics,
        levels=Config.DIFFICULTY_ORDER,
        time_limits=Config.QUIZ_TIME_LIMITS,
        unlocked_map=unlocked_map,
        best_map=best_map,
        preselect_topic=preselect_topic,
        preselect_level=preselect_level,
        active_attempt=active_attempt,
    )


@quiz_bp.route("/start", methods=["POST"])
@login_required
def start():
    topic_slug = request.form.get("topic_slug", "")
    difficulty = request.form.get("difficulty", "Beginner")
    mode = request.form.get("mode", "assessment")

    if difficulty not in Config.DIFFICULTY_ORDER:
        difficulty = "Beginner"
    if mode not in ("assessment", "practice"):
        mode = "assessment"

    conn = get_db_connection()
    try:
        topic = conn.execute("SELECT * FROM topics WHERE slug = ?", (topic_slug,)).fetchone()
        if not topic:
            flash("Selected topic was not found.", "error")
            return redirect(url_for("quiz.hub"))

        ensure_user_progress(conn, session["user_id"])

        if mode == "assessment" and not is_level_unlocked(conn, session["user_id"], topic["id"], difficulty):
            flash(f"{topic['name']} ({difficulty}) is locked! Score 60%+ on the previous level first.", "warning")
            return redirect(url_for("quiz.hub", topic=topic_slug))

        attempt_id, used_ai, fallback_used = create_quiz_attempt(
         conn, session["user_id"], topic, difficulty, mode
        )
        if not attempt_id:
            flash("No questions are available for this topic yet.", "error")
            return redirect(url_for("quiz.hub", topic=topic_slug))

        if mode == "assessment":
            if used_ai:
                flash("Gemini AI crafted 15 fresh questions for your assessment. Good luck!", "info")
            elif fallback_used:
                flash("Gemini AI is currently resting—launched a verified curated Assessment Quiz instead!", "warning")

        return redirect(url_for("quiz.take_quiz", attempt_id=attempt_id))
    finally:
        conn.close()


@quiz_bp.route("/attempt/<int:attempt_id>")
@login_required
def take_quiz(attempt_id):
    conn = get_db_connection()
    try:
        attempt = conn.execute(
            """
            SELECT qa.*, t.name AS topic_name, t.slug AS topic_slug
            FROM quiz_attempts qa
            JOIN topics t ON qa.topic_id = t.id
            WHERE qa.id = ? AND qa.user_id = ?
            """,
            (attempt_id, session["user_id"]),
        ).fetchone()

        if not attempt:
            abort(404)

        if attempt["status"] == "completed":
            return redirect(url_for("quiz.results", attempt_id=attempt_id))

        remaining_seconds = get_remaining_seconds(attempt)
        if remaining_seconds <= 0:
            grade_quiz_attempt(conn, attempt_id, session["user_id"], {})
            flash("Time expired! Your quiz was automatically submitted.", "warning")
            return redirect(url_for("quiz.results", attempt_id=attempt_id))

        # Never send correct_option or explanation to the active quiz page
        questions = conn.execute(
            """
            SELECT aa.question_order, q.question_text,
                   q.option_a, q.option_b, q.option_c, q.option_d
            FROM attempt_answers aa
            JOIN questions q ON aa.question_id = q.id
            WHERE aa.attempt_id = ?
            ORDER BY aa.question_order ASC
            """,
            (attempt_id,),
        ).fetchall()
    finally:
        conn.close()

    return render_template(
        "quiz/take_quiz.html",
        attempt=attempt,
        questions=questions,
        remaining_seconds=remaining_seconds,
    )


@quiz_bp.route("/attempt/<int:attempt_id>/submit", methods=["POST"])
@login_required
def submit_quiz(attempt_id):
    conn = get_db_connection()
    try:
        attempt = conn.execute(
            "SELECT * FROM quiz_attempts WHERE id = ? AND user_id = ?",
            (attempt_id, session["user_id"]),
        ).fetchone()
        if not attempt:
            abort(404)

        submitted_answers = {}
        for i in range(1, (attempt["total_questions"] or 15) + 1):
            val = request.form.get(f"answer_{i}")
            if val in ("A", "B", "C", "D"):
                submitted_answers[str(i)] = val

        updated_attempt, newly_unlocked = grade_quiz_attempt(
            conn, attempt_id, session["user_id"], submitted_answers
        )

        if newly_unlocked:
            flash(f"Awesome job! You unlocked the {newly_unlocked} level for this topic!", "success")
        elif updated_attempt and updated_attempt["passed"]:
            flash("Great score! You passed this quiz.", "success")
        else:
            flash("Quiz submitted! Review your answers below to sharpen weak areas.", "info")

        return redirect(url_for("quiz.results", attempt_id=attempt_id))
    finally:
        conn.close()


@quiz_bp.route("/results/<int:attempt_id>")
@login_required
def results(attempt_id):
    conn = get_db_connection()
    try:
        attempt = conn.execute(
            """
            SELECT qa.*, t.name AS topic_name, t.slug AS topic_slug
            FROM quiz_attempts qa
            JOIN topics t ON qa.topic_id = t.id
            WHERE qa.id = ? AND qa.user_id = ?
            """,
            (attempt_id, session["user_id"]),
        ).fetchone()

        if not attempt:
            abort(404)

        if attempt["status"] != "completed":
            return redirect(url_for("quiz.take_quiz", attempt_id=attempt_id))

        review_items = conn.execute(
            """
            SELECT aa.id AS attempt_answer_id, aa.question_order,
                   aa.selected_option, aa.is_correct, aa.ai_feedback,
                   q.question_text, q.option_a, q.option_b, q.option_c, q.option_d,
                   q.correct_option, q.explanation
            FROM attempt_answers aa
            JOIN questions q ON aa.question_id = q.id
            WHERE aa.attempt_id = ?
            ORDER BY aa.question_order ASC
            """,
            (attempt_id,),
        ).fetchall()

        unlocked_row = conn.execute(
            "SELECT unlocked_level FROM user_topic_progress WHERE user_id = ? AND topic_id = ?",
            (session["user_id"], attempt["topic_id"]),
        ).fetchone()
        unlocked_level = unlocked_row["unlocked_level"] if unlocked_row else "Beginner"
    finally:
        conn.close()

    mins = attempt["time_taken_seconds"] // 60
    secs = attempt["time_taken_seconds"] % 60
    time_formatted = f"{mins}m {secs:02d}s"

    return render_template(
        "quiz/results.html",
        attempt=attempt,
        review_items=review_items,
        time_formatted=time_formatted,
        unlocked_level=unlocked_level,
    )

@quiz_bp.route("/api/explain-answer", methods=["POST"])
@login_required
def api_explain_answer():
    data = request.get_json(silent=True) or {}
    attempt_answer_id = data.get("attempt_answer_id")
    if not attempt_answer_id:
        return jsonify({"error": "Missing attempt_answer_id"}), 400

    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT aa.id, aa.selected_option, aa.ai_feedback,
                   q.question_text, q.option_a, q.option_b, q.option_c, q.option_d, q.correct_option
            FROM attempt_answers aa
            JOIN quiz_attempts qa ON aa.attempt_id = qa.id
            JOIN questions q ON aa.question_id = q.id
            WHERE aa.id = ? AND qa.user_id = ?
            """,
            (attempt_answer_id, session["user_id"]),
        ).fetchone()

        if not row:
            return jsonify({"error": "Answer record not found."}), 404

        # Return cached explanation if already generated once
        if row["ai_feedback"]:
            return jsonify({"explanation": row["ai_feedback"]})

        options = {
            "A": f"A) {row['option_a']}",
            "B": f"B) {row['option_b']}",
            "C": f"C) {row['option_c']}",
            "D": f"D) {row['option_d']}",
        }
        selected_text = options.get(row["selected_option"], "No option selected (Unanswered)")
        correct_text = options[row["correct_option"]]

        ai_text = explain_wrong_answer(row["question_text"], selected_text, correct_text)

        conn.execute(
            "UPDATE attempt_answers SET ai_feedback = ? WHERE id = ?",
            (ai_text, row["id"]),
        )
        conn.commit()
        return jsonify({"explanation": ai_text})
    finally:
        conn.close()