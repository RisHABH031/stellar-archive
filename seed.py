import json
import os
from config import BASE_DIR
from database import get_db_connection, init_db


def load_json(relative_path):
    full_path = os.path.join(BASE_DIR, relative_path)
    with open(full_path, "r", encoding="utf-8") as file:
        return json.load(file)


def seed_database():
    init_db()
    conn = get_db_connection()
    cursor = conn.cursor()

    articles_data = load_json(os.path.join("data", "articles.json"))
    questions_data = load_json(os.path.join("data", "curated_questions.json"))

    # 1. Seed Topics
    for topic in articles_data["topics"]:
        cursor.execute(
            """
            INSERT OR IGNORE INTO topics (name, slug, description, nasa_query, icon, accent_color)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                topic["name"],
                topic["slug"],
                topic["description"],
                topic["nasa_query"],
                topic["icon"],
                topic["accent_color"],
            ),
        )

    cursor.execute("SELECT id, slug FROM topics")
    topic_map = {row["slug"]: row["id"] for row in cursor.fetchall()}

    # 2. Seed Articles
    for article in articles_data["articles"]:
        topic_id = topic_map.get(article["topic_slug"])
        if not topic_id:
            continue

        cursor.execute(
            """
            INSERT OR IGNORE INTO articles (topic_id, difficulty, title, summary, content, key_facts)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                topic_id,
                article["difficulty"],
                article["title"],
                article["summary"],
                article["content"],
                json.dumps(article["key_facts"]),
            ),
        )

    # 3. Seed Curated Questions (safe to re-run without duplicates)
    inserted_questions = 0
    for q in questions_data:
        topic_id = topic_map.get(q["topic_slug"])
        if not topic_id:
            continue

        cursor.execute(
            """
            SELECT id FROM questions
            WHERE topic_id = ? AND difficulty = ? AND question_text = ? AND source = 'curated'
            """,
            (topic_id, q["difficulty"], q["question_text"]),
        )
        if cursor.fetchone() is None:
            cursor.execute(
                """
                INSERT INTO questions (
                    topic_id, difficulty, question_text,
                    option_a, option_b, option_c, option_d,
                    correct_option, explanation, source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'curated')
                """,
                (
                    topic_id,
                    q["difficulty"],
                    q["question_text"],
                    q["option_a"],
                    q["option_b"],
                    q["option_c"],
                    q["option_d"],
                    q["correct_option"],
                    q["explanation"],
                ),
            )
            inserted_questions += 1

    conn.commit()

    topic_count = cursor.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    article_count = cursor.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    question_count = cursor.execute("SELECT COUNT(*) FROM questions WHERE source = 'curated'").fetchone()[0]
    conn.close()

    print(
        f"Seeding complete -> Topics: {topic_count}, "
        f"Articles: {article_count}, "
        f"Curated Questions: {question_count} (+{inserted_questions} new)"
    )


if __name__ == "__main__":
    seed_database()