from datetime import datetime, timezone
from config import Config
from services.ai_service import generate_ai_questions


def _parse_utc(ts_str):
    if not ts_str:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def is_level_unlocked(conn, user_id, topic_id, difficulty):
    row = conn.execute(
        "SELECT unlocked_level FROM user_topic_progress WHERE user_id = ? AND topic_id = ?",
        (user_id, topic_id),
    ).fetchone()
    unlocked = row["unlocked_level"] if row else "Beginner"
    return Config.DIFFICULTY_ORDER.index(difficulty) <= Config.DIFFICULTY_ORDER.index(unlocked)


def get_curated_questions(conn, topic_id, difficulty, limit=Config.QUIZ_QUESTION_COUNT):
    questions = conn.execute(
        """
        SELECT * FROM questions
        WHERE topic_id = ? AND difficulty = ? AND source = 'curated'
        ORDER BY RANDOM()
        LIMIT ?
        """,
        (topic_id, difficulty, limit),
    ).fetchall()

    if not questions:
        questions = conn.execute(
            """
            SELECT * FROM questions
            WHERE topic_id = ? AND source = 'curated'
            ORDER BY RANDOM()
            LIMIT ?
            """,
            (topic_id, limit),
        ).fetchall()

    return questions


def _save_ai_questions(conn, topic_id, difficulty, ai_questions):
    saved_ids = []
    for q in ai_questions:
        cursor = conn.execute(
            """
            INSERT INTO questions (
                topic_id, difficulty, question_text,
                option_a, option_b, option_c, option_d,
                correct_option, explanation, source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ai')
            """,
            (
                topic_id,
                difficulty,
                q["question_text"],
                q["option_a"],
                q["option_b"],
                q["option_c"],
                q["option_d"],
                q["correct_option"],
                q["explanation"],
            ),
        )
        saved_ids.append(cursor.lastrowid)
    return saved_ids


def create_quiz_attempt(conn, user_id, topic, difficulty, mode):
    """
    Creates a quiz attempt.
    - Assessment Mode: Attempts Gemini AI generation (15 questions), falls back to curated bank if needed.
    - Practice Mode: Always pulls from the curated SQLite Question Bank.
    Returns (attempt_id, used_ai, fallback_used).
    """
    time_limit = Config.QUIZ_TIME_LIMITS.get(difficulty, 600)
    used_ai = 0
    fallback_used = False
    question_ids = []

    if mode == "assessment":
        ai_questions = generate_ai_questions(
            topic["name"], difficulty, Config.QUIZ_QUESTION_COUNT
        )
        if ai_questions:
            question_ids = _save_ai_questions(conn, topic["id"], difficulty, ai_questions)
            used_ai = 1
        else:
            fallback_used = True

    if not question_ids:
        curated = get_curated_questions(conn, topic["id"], difficulty, Config.QUIZ_QUESTION_COUNT)
        question_ids = [q["id"] for q in curated]

    if not question_ids:
        return None, 0, fallback_used

    started_at = datetime.now(timezone.utc).isoformat()
    cursor = conn.execute(
        """
        INSERT INTO quiz_attempts (
            user_id, topic_id, difficulty, mode,
            total_questions, used_ai, time_limit_seconds,
            status, started_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 'in_progress', ?)
        """,
        (
            user_id,
            topic["id"],
            difficulty,
            mode,
            len(question_ids),
            used_ai,
            time_limit,
            started_at,
        ),
    )
    attempt_id = cursor.lastrowid

    for idx, q_id in enumerate(question_ids, start=1):
        conn.execute(
            """
            INSERT INTO attempt_answers (attempt_id, question_order, question_id)
            VALUES (?, ?, ?)
            """,
            (attempt_id, idx, q_id),
        )

    conn.commit()
    return attempt_id, used_ai, fallback_used


def get_remaining_seconds(attempt):
    started_at = _parse_utc(attempt["started_at"])
    elapsed = int((datetime.now(timezone.utc) - started_at).total_seconds())
    return max(0, attempt["time_limit_seconds"] - elapsed)


def grade_quiz_attempt(conn, attempt_id, user_id, submitted_answers):
    attempt = conn.execute(
        "SELECT * FROM quiz_attempts WHERE id = ? AND user_id = ?",
        (attempt_id, user_id),
    ).fetchone()

    if not attempt:
        return None, None

    if attempt["status"] == "completed":
        return attempt, None

    now = datetime.now(timezone.utc)
    started_at = _parse_utc(attempt["started_at"])
    elapsed = max(1, int((now - started_at).total_seconds()))
    time_taken = min(attempt["time_limit_seconds"], elapsed)

    answer_rows = conn.execute(
        """
        SELECT aa.id AS answer_row_id, aa.question_order, q.correct_option
        FROM attempt_answers aa
        JOIN questions q ON aa.question_id = q.id
        WHERE aa.attempt_id = ?
        ORDER BY aa.question_order ASC
        """,
        (attempt_id,),
    ).fetchall()

    score = 0
    for row in answer_rows:
        order_key = str(row["question_order"])
        selected = submitted_answers.get(order_key)
        if selected not in ("A", "B", "C", "D"):
            selected = None

        is_correct = 1 if selected == row["correct_option"] else 0
        score += is_correct

        conn.execute(
            """
            UPDATE attempt_answers
            SET selected_option = ?, is_correct = ?
            WHERE id = ?
            """,
            (selected, is_correct, row["answer_row_id"]),
        )

    total = attempt["total_questions"] or len(answer_rows)
    percentage = round((score / total) * 100, 1) if total > 0 else 0.0
    passed = 1 if percentage >= Config.PASSING_PERCENTAGE else 0

    conn.execute(
        """
        UPDATE quiz_attempts
        SET score = ?, percentage = ?, passed = ?,
            time_taken_seconds = ?, status = 'completed', completed_at = ?
        WHERE id = ?
        """,
        (score, percentage, passed, time_taken, now.isoformat(), attempt_id),
    )

    newly_unlocked = None
    if attempt["mode"] == "assessment" and passed == 1:
        progress = conn.execute(
            "SELECT unlocked_level FROM user_topic_progress WHERE user_id = ? AND topic_id = ?",
            (user_id, attempt["topic_id"]),
        ).fetchone()

        current_unlocked = progress["unlocked_level"] if progress else "Beginner"
        current_idx = Config.DIFFICULTY_ORDER.index(current_unlocked)
        attempt_idx = Config.DIFFICULTY_ORDER.index(attempt["difficulty"])

        if attempt_idx == current_idx and current_idx + 1 < len(Config.DIFFICULTY_ORDER):
            next_level = Config.DIFFICULTY_ORDER[current_idx + 1]
            conn.execute(
                """
                UPDATE user_topic_progress
                SET unlocked_level = ?
                WHERE user_id = ? AND topic_id = ?
                """,
                (next_level, user_id, attempt["topic_id"]),
            )
            newly_unlocked = next_level

    conn.commit()
    updated_attempt = conn.execute(
        "SELECT * FROM quiz_attempts WHERE id = ?",
        (attempt_id,),
    ).fetchone()
    return updated_attempt, newly_unlocked