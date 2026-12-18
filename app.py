import os
import sqlite3
from functools import wraps
from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "studypulse-dev-secret-change-in-prod")
DB_PATH = "database.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS study_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                study_date TEXT NOT NULL,
                notes TEXT NOT NULL,
                is_completed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        conn.commit()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Please login first."}), 401
        return fn(*args, **kwargs)

    return wrapper


def generate_ai_study_pack(subject: str, topic: str, notes: str) -> dict:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")

    plan = [
        f"Step 1 (20 min): Review core definitions and concepts for '{topic}' in {subject}.",
        f"Step 2 (25 min): Summarize key points from your notes: '{notes[:80]}{'...' if len(notes) > 80 else ''}'.",
        f"Step 3 (15 min): Solve 3 practice questions on {topic} without looking at notes.",
    ]
    quiz = [
        {
            "question": f"What is the most important core concept of '{topic}' in {subject}?",
            "answer": f"Focus on the key definitions, formulas/rules, and real examples covered in your '{topic}' notes.",
        },
        {
            "question": f"How would you explain '{topic}' to a classmate in 2 minutes?",
            "answer": "State the problem it solves, how it works step-by-step, and one practical example.",
        },
    ]

    return {
        "mode": "API Enabled" if api_key else "Demo Mode (No API Key Required)",
        "study_plan": plan,
        "quiz": quiz,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/auth/status", methods=["GET"])
def auth_status():
    if "user_id" in session:
        return jsonify(
            {
                "logged_in": True,
                "user": {
                    "id": session["user_id"],
                    "name": session.get("user_name", "Student"),
                    "email": session.get("user_email", ""),
                },
            }
        ), 200
    return jsonify({"logged_in": False, "user": None}), 200


@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not name or not email or not password:
        return jsonify({"error": "Name, email, and password are required."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    pw_hash = generate_password_hash(password)
    try:
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, pw_hash),
            )
            conn.commit()
            user_id = cur.lastrowid

        session["user_id"] = user_id
        session["user_name"] = name
        session["user_email"] = email
        return jsonify(
            {
                "message": "Account created and logged in!",
                "user": {"id": user_id, "name": name, "email": email},
            }
        ), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this email already exists."}), 409
    except Exception as e:
        return jsonify({"error": f"Registration failed: {str(e)}"}), 500


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    try:
        with get_db() as conn:
            user = conn.execute(
                "SELECT id, name, email, password_hash FROM users WHERE email = ?",
                (email,),
            ).fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify({"error": "Invalid email or password."}), 401

        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        session["user_email"] = user["email"]
        return jsonify(
            {
                "message": "Logged in successfully!",
                "user": {"id": user["id"], "name": user["name"], "email": user["email"]},
            }
        ), 200
    except Exception as e:
        return jsonify({"error": f"Login failed: {str(e)}"}), 500


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out."}), 200


@app.route("/api/items", methods=["GET"])
@login_required
def get_items():
    search = str(request.args.get("search", "")).strip().lower()
    try:
        with get_db() as conn:
            rows = conn.execute(
                """
                SELECT id, subject, topic, study_date, notes, is_completed, created_at
                FROM study_items
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (session["user_id"],),
            ).fetchall()
        items = [dict(row) for row in rows]
        if search:
            items = [
                i
                for i in items
                if search in i["subject"].lower()
                or search in i["topic"].lower()
                or search in i["notes"].lower()
            ]
        return jsonify(items), 200
    except Exception as e:
        return jsonify({"error": f"Failed to fetch study items: {str(e)}"}), 500


@app.route("/api/items", methods=["POST"])
@login_required
def create_item():
    data = request.get_json(silent=True) or {}
    subject = str(data.get("subject", "")).strip()
    topic = str(data.get("topic", "")).strip()
    study_date = str(data.get("study_date", "")).strip()
    notes = str(data.get("notes", "")).strip()

    if not subject or not topic or not study_date or not notes:
        return jsonify({"error": "All fields (subject, topic, study_date, notes) are required."}), 400

    try:
        with get_db() as conn:
            cursor = conn.execute(
                """
                INSERT INTO study_items (user_id, subject, topic, study_date, notes, is_completed)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (session["user_id"], subject, topic, study_date, notes),
            )
            conn.commit()
            new_id = cursor.lastrowid
            row = conn.execute(
                """
                SELECT id, subject, topic, study_date, notes, is_completed, created_at
                FROM study_items
                WHERE id = ? AND user_id = ?
                """,
                (new_id, session["user_id"]),
            ).fetchone()
        return jsonify(dict(row)), 201
    except Exception as e:
        return jsonify({"error": f"Database error while saving item: {str(e)}"}), 500


@app.route("/api/items/<int:item_id>/toggle", methods=["PATCH"])
@login_required
def toggle_item(item_id: int):
    try:
        with get_db() as conn:
            row = conn.execute(
                "SELECT is_completed FROM study_items WHERE id = ? AND user_id = ?",
                (item_id, session["user_id"]),
            ).fetchone()
            if not row:
                return jsonify({"error": "Study item not found."}), 404
            next_val = 0 if row["is_completed"] else 1
            conn.execute(
                "UPDATE study_items SET is_completed = ? WHERE id = ? AND user_id = ?",
                (next_val, item_id, session["user_id"]),
            )
            conn.commit()
        return jsonify({"id": item_id, "is_completed": next_val}), 200
    except Exception as e:
        return jsonify({"error": f"Failed to update status: {str(e)}"}), 500


@app.route("/api/items/<int:item_id>", methods=["DELETE"])
@login_required
def delete_item(item_id: int):
    try:
        with get_db() as conn:
            cur = conn.execute(
                "DELETE FROM study_items WHERE id = ? AND user_id = ?",
                (item_id, session["user_id"]),
            )
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Study item not found."}), 404
        return jsonify({"message": "Deleted successfully."}), 200
    except Exception as e:
        return jsonify({"error": f"Failed to delete item: {str(e)}"}), 500


@app.route("/api/generate-ai", methods=["POST"])
@login_required
def generate_ai():
    data = request.get_json(silent=True) or {}
    subject = str(data.get("subject", "")).strip()
    topic = str(data.get("topic", "")).strip()
    notes = str(data.get("notes", "")).strip()

    if not subject or not topic:
        return jsonify({"error": "Please enter both Subject and Topic to generate AI study help."}), 400

    pack = generate_ai_study_pack(subject, topic, notes)
    return jsonify(pack), 200


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
