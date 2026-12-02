from flask import Blueprint, render_template, session, jsonify
from database import get_db_connection
from routes.auth import login_required, ensure_user_progress
from services.ai_service import generate_learning_recommendations

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


def _build_progress_summary(conn, user_id):
    topics = conn.execute("SELECT * FROM topics ORDER BY id ASC").fetchall()
    progress_rows = conn.execute(
        "SELECT * FROM user_topic_progress WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    prog_map = {r["topic_id"]: r for r in progress_rows}

    avg_rows = conn.execute(
        """
        SELECT topic_id, COUNT(*) AS attempts, ROUND(AVG(percentage), 1) AS avg_pct
        FROM quiz_attempts
        WHERE user_id = ? AND status = 'completed'
        GROUP BY topic_id
        """,
        (user_id,),
    ).fetchall()
    avg_map = {r["topic_id"]: r for r in avg_rows}

    topic_cards = []
    ai_summary = []
    total_read = 0

    for t in topics:
        p = prog_map.get(t["id"])
        unlocked = p["unlocked_level"] if p else "Beginner"
        read_count = (
            int(p["beginner_read"]) + int(p["intermediate_read"]) + int(p["advanced_read"])
            if p
            else 0
        )
        total_read += read_count

        stats = avg_map.get(t["id"])
        avg_pct = float(stats["avg_pct"]) if stats and stats["avg_pct"] is not None else None
        attempts_count = stats["attempts"] if stats else 0

        topic_cards.append({
            "id": t["id"],
            "name": t["name"],
            "slug": t["slug"],
            "accent_color": t["accent_color"],
            "unlocked_level": unlocked,
            "read_count": read_count,
            "avg_pct": avg_pct,
            "attempts_count": attempts_count,
        })

        ai_summary.append({
            "topic": t["name"],
            "unlocked_level": unlocked,
            "lessons_read": f"{read_count}/3",
            "quizzes_taken": attempts_count,
            "average_score_percent": avg_pct if avg_pct is not None else "Not attempted yet",
        })

    return topic_cards, ai_summary, total_read, len(topics) * 3


def _rule_based_fallback_advice(topic_cards):
    not_started = [t["name"] for t in topic_cards if t["attempts_count"] == 0]
    weakest = sorted(
        [t for t in topic_cards if t["avg_pct"] is not None],
        key=lambda x: x["avg_pct"],
    )

    lines = []
    if weakest and weakest[0]["avg_pct"] < 60:
        w = weakest[0]
        lines.append(
            f"1. Prioritize revising {w['name']} ({w['unlocked_level']}) in the Space Encyclopedia—your current average is {w['avg_pct']}%."
        )
    if not_started:
        lines.append(
            f"2. Explore {not_started[0]} next! Read its Beginner lesson and try the Practice Bank before taking the timed assessment."
        )
    lines.append(
        "3. Use the 'Ask AI: Why was my answer wrong?' button on past quiz results to clear up tricky concepts before retaking assessments."
    )
    return "\n".join(lines[:3])


@dashboard_bp.route("/")
@login_required
def index():
    user_id = session["user_id"]
    conn = get_db_connection()
    try:
        ensure_user_progress(conn, user_id)
        topic_cards, _, total_read, total_lessons = _build_progress_summary(conn, user_id)

        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_quizzes,
                COALESCE(ROUND(AVG(percentage), 1), 0) AS avg_score,
                COALESCE(SUM(CASE WHEN mode = 'assessment' AND passed = 1 THEN 1 ELSE 0 END), 0) AS passed_assessments
            FROM quiz_attempts
            WHERE user_id = ? AND status = 'completed'
            """,
            (user_id,),
        ).fetchone()

        recent_attempts = conn.execute(
            """
            SELECT qa.*, t.name AS topic_name, t.slug AS topic_slug
            FROM quiz_attempts qa
            JOIN topics t ON qa.topic_id = t.id
            WHERE qa.user_id = ? AND qa.status = 'completed'
            ORDER BY qa.completed_at DESC, qa.id DESC
            LIMIT 10
            """,
            (user_id,),
        ).fetchall()

        # Last 8 quizzes in chronological order for line chart
        trend_rows = list(reversed(recent_attempts[:8]))
    finally:
        conn.close()

    chart_data = {
        "topic_labels": [t["name"].split("&")[0].strip() for t in topic_cards],
        "topic_scores": [t["avg_pct"] if t["avg_pct"] is not None else 0 for t in topic_cards],
        "topic_colors": [t["accent_color"] for t in topic_cards],
        "trend_labels": [f"{r['topic_name'].split('&')[0].strip()} ({r['difficulty'][:3]})" for r in trend_rows],
        "trend_scores": [r["percentage"] for r in trend_rows],
    }

    # Check if cached AI advice matches current quiz count
    total_quizzes = totals["total_quizzes"]
    cached_advice = None
    if session.get("ai_advice") and session.get("ai_advice_quiz_count") == total_quizzes:
        cached_advice = session.get("ai_advice")

    return render_template(
        "dashboard.html",
        totals=totals,
        total_read=total_read,
        total_lessons=total_lessons,
        topic_cards=topic_cards,
        recent_attempts=recent_attempts,
        chart_data=chart_data,
        cached_advice=cached_advice,
    )


@dashboard_bp.route("/api/recommendations", methods=["POST"])
@login_required
def api_recommendations():
    user_id = session["user_id"]
    conn = get_db_connection()
    try:
        ensure_user_progress(conn, user_id)
        topic_cards, ai_summary, _, _ = _build_progress_summary(conn, user_id)
        total_quizzes = conn.execute(
            "SELECT COUNT(*) FROM quiz_attempts WHERE user_id = ? AND status = 'completed'",
            (user_id,),
        ).fetchone()[0]
    finally:
        conn.close()

    advice = generate_learning_recommendations(ai_summary)
    used_ai = True
    if not advice:
        advice = _rule_based_fallback_advice(topic_cards)
        used_ai = False

    session["ai_advice"] = advice
    session["ai_advice_quiz_count"] = total_quizzes

    return jsonify({"advice": advice, "used_ai": used_ai})