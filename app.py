from flask import Flask, render_template, request, jsonify
from config import Config
from database import get_db_connection, init_db
from routes.auth import auth_bp, login_required
from routes.encyclopedia import encyclopedia_bp
from routes.quiz import quiz_bp
from routes.dashboard import dashboard_bp
from services.ai_service import ask_astro_chatbot

app = Flask(__name__)
app.config.from_object(Config)

init_db()

# Register Blueprints
app.register_blueprint(auth_bp)
app.register_blueprint(encyclopedia_bp)
app.register_blueprint(quiz_bp)
app.register_blueprint(dashboard_bp)


@app.route("/")
def index():
    conn = get_db_connection()
    try:
        topics = conn.execute("SELECT * FROM topics ORDER BY id ASC").fetchall()
    finally:
        conn.close()
    return render_template("index.html", topics=topics)


@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()
    history = data.get("history", [])

    if not message:
        return jsonify({"reply": "Ask me any astronomy question!"}), 400
    if len(message) > 500:
        return jsonify({"reply": "Please keep your question under 500 characters."}), 400

    reply = ask_astro_chatbot(message, history)
    return jsonify({"reply": reply})


if __name__ == "__main__":
    app.run(debug=True)