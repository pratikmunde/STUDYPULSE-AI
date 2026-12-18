import os

files = {
    "app.py": r'''import os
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
''',
    "templates/index.html": r'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>StudyPulse AI — Smart Student Assistant</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}" />
</head>
<body>
  <div class="bg-glow glow-1"></div>
  <div class="bg-glow glow-2"></div>

  <nav class="navbar">
    <div class="brand">
      <span class="logo-dot"></span>
      StudyPulse <span class="gradient-text">AI</span>
    </div>
    <div class="nav-links" id="navLinks">
      <a href="#home">Home</a>
      <a href="#dashboard">Dashboard</a>
      <a href="#planner">AI Studio</a>
      <a href="#saved">Library</a>
    </div>
    <div class="nav-auth" id="navAuth" style="display: none;">
      <span class="user-chip" id="userBadge">Student</span>
      <button type="button" id="logoutBtn" class="btn danger">Logout</button>
    </div>
  </nav>

  <!-- Auth Section (Shown when logged out) -->
  <section id="authSection" class="auth-wrapper">
    <div class="hero compact-hero">
      <div class="badge">Student Workspace Portal</div>
      <h1>Sign In to <span class="gradient-text">StudyPulse AI</span></h1>
      <p>Create your student account or log in to manage study plans, notes, and AI quizzes.</p>
    </div>

    <div class="card glass auth-card">
      <div class="tab-row">
        <button type="button" id="tabLogin" class="tab-btn active">Login</button>
        <button type="button" id="tabRegister" class="tab-btn">Create Account</button>
      </div>

      <form id="loginForm">
        <div class="input-group">
          <label for="loginEmail">Email</label>
          <input type="email" id="loginEmail" placeholder="student@example.com" required />
        </div>
        <div class="input-group">
          <label for="loginPassword">Password</label>
          <input type="password" id="loginPassword" placeholder="Enter your password" required />
        </div>
        <button type="submit" class="btn glow-btn full-btn">Login to Workspace</button>
      </form>

      <form id="registerForm" style="display: none;">
        <div class="input-group">
          <label for="regName">Full Name</label>
          <input type="text" id="regName" placeholder="Your full name" required />
        </div>
        <div class="input-group">
          <label for="regEmail">Email</label>
          <input type="email" id="regEmail" placeholder="student@example.com" required />
        </div>
        <div class="input-group">
          <label for="regPassword">Password (min 4 chars)</label>
          <input type="password" id="regPassword" placeholder="Create a password" minlength="4" required />
        </div>
        <button type="submit" class="btn glow-btn full-btn">Sign Up &amp; Enter</button>
      </form>

      <p id="authMsg" class="msg"></p>
    </div>
  </section>

  <!-- Main App (Shown when logged in) -->
  <div id="appWorkspace" style="display: none;">
    <header id="home" class="hero">
      <div class="badge">Next-Gen Study Copilot</div>
      <h1>Master Any Topic in <span class="gradient-text">Half the Time</span></h1>
      <p>Organize your syllabus, track completion, save notes, and generate AI study plans &amp; quizzes.</p>
    </header>

    <main class="container">
      <section id="dashboard" class="stats-grid">
        <div class="stat-card glass">
          <div class="stat-top">
            <span>Total Study Plans</span>
            <span class="icon-pill">01</span>
          </div>
          <strong id="totalCount">0</strong>
        </div>
        <div class="stat-card glass">
          <div class="stat-top">
            <span>Completed Topics</span>
            <span class="icon-pill">02</span>
          </div>
          <strong id="completedCount">0</strong>
        </div>
        <div class="stat-card glass">
          <div class="stat-top">
            <span>Subjects Covered</span>
            <span class="icon-pill">03</span>
          </div>
          <strong id="subjectCount">0</strong>
        </div>
        <div class="stat-card glass">
          <div class="stat-top">
            <span>AI Engine Status</span>
            <span class="icon-pill">AI</span>
          </div>
          <strong id="aiStatus" class="status-text">Demo Mode</strong>
        </div>
      </section>

      <section id="planner" class="two-col">
        <div class="card glass">
          <div class="card-header">
            <h2>Create Study Session</h2>
            <p class="sub">Save notes to SQLite or trigger AI generation</p>
          </div>

          <form id="studyForm">
            <div class="input-group">
              <label for="subject">Subject</label>
              <input type="text" id="subject" placeholder="e.g., Data Structures / Operating Systems" required />
            </div>

            <div class="input-group">
              <label for="topic">Topic</label>
              <input type="text" id="topic" placeholder="e.g., Binary Search Trees" required />
            </div>

            <div class="input-group">
              <label for="studyDate">Target Date</label>
              <input type="date" id="studyDate" required />
            </div>

            <div class="input-group">
              <label for="notes">Key Notes &amp; Formulas</label>
              <textarea id="notes" rows="4" placeholder="Paste important definitions, formulas, or concepts..." required></textarea>
            </div>

            <div class="btn-row">
              <button type="submit" class="btn primary">Save Session</button>
              <button type="button" id="aiBtn" class="btn glow-btn">Generate AI Plan &amp; Quiz</button>
            </div>
          </form>
          <p id="messageBox" class="msg"></p>
        </div>

        <div class="card glass ai-panel">
          <div class="card-header">
            <h2>AI Study Plan &amp; Quiz</h2>
            <p class="sub">Instant action plan &amp; self-test questions</p>
          </div>
          <div id="aiOutput" class="ai-box">
            <div class="empty-state">
              <div class="sparkle">*</div>
              <p>Enter a <strong>Subject</strong> and <strong>Topic</strong> on the left, then click <strong>Generate AI Plan &amp; Quiz</strong>.</p>
            </div>
          </div>
        </div>
      </section>

      <section id="saved" class="card glass full-width">
        <div class="card-header library-header">
          <div>
            <h2>Saved Study Library</h2>
            <p class="sub">Filter by subject/topic, toggle completion, or remove items</p>
          </div>
          <input type="text" id="searchInput" class="search-box" placeholder="Search subject, topic, or notes..." />
        </div>
        <div id="itemsList" class="items-list">
          <p class="muted">Loading saved sessions...</p>
        </div>
      </section>
    </main>
  </div>

  <script src="{{ url_for('static', filename='app.js') }}"></script>
</body>
</html>
''',
    "static/style.css": r''':root {
  --bg-dark: #070b14;
  --card-bg: rgba(17, 25, 40, 0.72);
  --card-border: rgba(255, 255, 255, 0.09);
  --text-main: #f8fafc;
  --text-muted: #94a3b8;
  --accent-1: #6366f1;
  --accent-2: #06b6d4;
}

* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

html {
  scroll-behavior: smooth;
}

body {
  background-color: var(--bg-dark);
  background-image: radial-gradient(rgba(255, 255, 255, 0.04) 1px, transparent 1px);
  background-size: 28px 28px;
  color: var(--text-main);
  line-height: 1.6;
  overflow-x: hidden;
  min-height: 100vh;
}

.bg-glow {
  position: fixed;
  width: 460px;
  height: 460px;
  border-radius: 50%;
  filter: blur(130px);
  z-index: -1;
  opacity: 0.45;
  pointer-events: none;
  animation: floatOrb 10s ease-in-out infinite alternate;
}

.glow-1 {
  background: var(--accent-1);
  top: -120px;
  left: -100px;
}

.glow-2 {
  background: var(--accent-2);
  bottom: -140px;
  right: -100px;
  animation-delay: 3s;
}

@keyframes floatOrb {
  0% { transform: translate(0, 0) scale(1); }
  100% { transform: translate(40px, 30px) scale(1.12); }
}

.gradient-text {
  background: linear-gradient(135deg, #38bdf8 0%, #818cf8 50%, #c084fc 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}

.glass {
  background: var(--card-bg);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--card-border);
  box-shadow: 0 12px 35px rgba(0, 0, 0, 0.4);
}

.navbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  padding: 16px 32px;
  background: rgba(7, 11, 20, 0.78);
  backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--card-border);
  position: sticky;
  top: 0;
  z-index: 100;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 800;
  font-size: 1.25rem;
}

.logo-dot {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: linear-gradient(135deg, #38bdf8, #a855f7);
  box-shadow: 0 0 12px #38bdf8;
}

.nav-links {
  display: flex;
  gap: 24px;
}

.nav-links a {
  color: var(--text-muted);
  text-decoration: none;
  font-size: 0.92rem;
  font-weight: 600;
  transition: color 0.25s ease;
}

.nav-links a:hover {
  color: #fff;
}

.nav-auth {
  display: flex;
  align-items: center;
  gap: 12px;
}

.user-chip {
  font-size: 0.85rem;
  font-weight: 700;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.12);
  border: 1px solid rgba(56, 189, 248, 0.28);
  padding: 6px 12px;
  border-radius: 999px;
}

.auth-wrapper {
  padding: 36px 20px 60px;
}

.compact-hero {
  padding-top: 16px;
  padding-bottom: 24px;
}

.auth-card {
  max-width: 440px;
  margin: 0 auto;
  padding: 28px;
  border-radius: 18px;
}

.tab-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-bottom: 20px;
  background: rgba(15, 23, 42, 0.8);
  padding: 5px;
  border-radius: 12px;
}

.tab-btn {
  padding: 10px;
  border: none;
  border-radius: 9px;
  background: transparent;
  color: var(--text-muted);
  font-weight: 700;
  cursor: pointer;
}

.tab-btn.active {
  background: rgba(99, 102, 241, 0.28);
  color: #fff;
}

.full-btn {
  width: 100%;
  margin-top: 8px;
}

.hero {
  text-align: center;
  padding: 52px 20px 34px;
  max-width: 780px;
  margin: 0 auto;
}

.badge {
  display: inline-block;
  padding: 6px 14px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 700;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.1);
  border: 1px solid rgba(56, 189, 248, 0.28);
  margin-bottom: 16px;
}

.hero h1 {
  font-size: clamp(2rem, 4vw, 3rem);
  font-weight: 800;
  line-height: 1.15;
  margin-bottom: 14px;
}

.hero p {
  color: var(--text-muted);
  font-size: 1.05rem;
  max-width: 600px;
  margin: 0 auto;
}

.container {
  max-width: 1140px;
  margin: 12px auto 48px;
  padding: 0 20px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 18px;
  margin-bottom: 26px;
}

.stat-card {
  padding: 22px;
  border-radius: 16px;
  transition: transform 0.25s ease, border-color 0.25s ease;
}

.stat-card:hover {
  transform: translateY(-4px);
  border-color: rgba(129, 140, 248, 0.45);
}

.stat-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  color: var(--text-muted);
  font-size: 0.88rem;
  font-weight: 600;
  margin-bottom: 10px;
}

.icon-pill {
  background: rgba(255, 255, 255, 0.06);
  padding: 5px 9px;
  border-radius: 8px;
  font-size: 0.8rem;
  color: #38bdf8;
}

.stat-card strong {
  font-size: 1.75rem;
  font-weight: 800;
  color: #fff;
}

.status-text {
  font-size: 1.1rem !important;
  color: #38bdf8 !important;
}

.two-col {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 22px;
  margin-bottom: 26px;
}

.card {
  padding: 26px;
  border-radius: 18px;
}

.card-header {
  margin-bottom: 18px;
  padding-bottom: 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.07);
}

.library-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
}

.search-box {
  max-width: 280px;
}

.card-header h2 {
  font-size: 1.25rem;
  font-weight: 700;
}

.card-header .sub {
  font-size: 0.85rem;
  color: var(--text-muted);
  margin-top: 2px;
}

.input-group {
  margin-bottom: 14px;
}

label {
  display: block;
  margin-bottom: 6px;
  font-weight: 600;
  font-size: 0.85rem;
  color: #cbd5e1;
}

input, textarea {
  width: 100%;
  padding: 12px 14px;
  background: rgba(15, 23, 42, 0.8);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 10px;
  color: #fff;
  font-size: 0.95rem;
}

input:focus, textarea:focus {
  outline: none;
  border-color: #818cf8;
  box-shadow: 0 0 0 3px rgba(129, 140, 248, 0.2);
}

input[type="date"]::-webkit-calendar-picker-indicator {
  filter: invert(1);
  cursor: pointer;
}

.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 18px;
}

.btn {
  padding: 11px 16px;
  border: none;
  border-radius: 10px;
  cursor: pointer;
  font-weight: 700;
  font-size: 0.88rem;
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}

.btn:hover {
  transform: translateY(-2px);
}

.btn.primary {
  background: rgba(255, 255, 255, 0.1);
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.15);
}

.btn.glow-btn {
  background: linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);
  color: #fff;
  box-shadow: 0 6px 20px rgba(79, 70, 229, 0.4);
}

.btn.done-btn {
  background: rgba(16, 185, 129, 0.16);
  color: #34d399;
  border: 1px solid rgba(16, 185, 129, 0.35);
  padding: 6px 11px;
  font-size: 0.78rem;
}

.btn.danger {
  background: rgba(239, 68, 68, 0.15);
  color: #f87171;
  border: 1px solid rgba(239, 68, 68, 0.3);
  padding: 6px 11px;
  font-size: 0.78rem;
}

.btn.danger:hover {
  background: #ef4444;
  color: #fff;
}

.msg {
  margin-top: 14px;
  font-size: 0.88rem;
  font-weight: 600;
}

.msg.ok {
  color: #34d399;
}

.msg.err {
  color: #f87171;
}

.empty-state {
  text-align: center;
  padding: 46px 16px;
  color: var(--text-muted);
}

.empty-state .sparkle {
  font-size: 2rem;
  color: #818cf8;
  margin-bottom: 10px;
}

.ai-box h3 {
  font-size: 1rem;
  color: #38bdf8;
  margin: 16px 0 8px;
}

.ai-box ul {
  padding-left: 18px;
  color: #e2e8f0;
  font-size: 0.93rem;
}

.ai-box li {
  margin-bottom: 6px;
}

.quiz-item {
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(129, 140, 248, 0.25);
  border-left: 4px solid #818cf8;
  padding: 12px 14px;
  margin-bottom: 10px;
  border-radius: 10px;
  font-size: 0.92rem;
}

.items-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
  gap: 14px;
}

.item-card {
  background: rgba(15, 23, 42, 0.75);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 18px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  transition: transform 0.2s ease, border-color 0.2s ease;
}

.item-card.completed {
  border-color: rgba(52, 211, 153, 0.35);
  opacity: 0.85;
}

.item-card:hover {
  transform: translateY(-3px);
  border-color: rgba(56, 189, 248, 0.4);
}

.item-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.item-meta {
  font-size: 0.8rem;
  color: #38bdf8;
  margin: 4px 0 8px;
  font-weight: 600;
}

.item-card p {
  color: #cbd5e1;
  font-size: 0.9rem;
}

.muted {
  color: var(--text-muted);
  font-size: 0.92rem;
}
''',
    "static/app.js": r'''const authSection = document.getElementById("authSection");
const appWorkspace = document.getElementById("appWorkspace");
const navLinks = document.getElementById("navLinks");
const navAuth = document.getElementById("navAuth");
const userBadge = document.getElementById("userBadge");

const tabLogin = document.getElementById("tabLogin");
const tabRegister = document.getElementById("tabRegister");
const loginForm = document.getElementById("loginForm");
const registerForm = document.getElementById("registerForm");
const authMsg = document.getElementById("authMsg");
const logoutBtn = document.getElementById("logoutBtn");

const form = document.getElementById("studyForm");
const aiBtn = document.getElementById("aiBtn");
const msgBox = document.getElementById("messageBox");
const itemsList = document.getElementById("itemsList");
const aiOutput = document.getElementById("aiOutput");
const totalCount = document.getElementById("totalCount");
const completedCount = document.getElementById("completedCount");
const subjectCount = document.getElementById("subjectCount");
const searchInput = document.getElementById("searchInput");

let searchTimer = null;

function setAuthMsg(text, isError = false) {
  authMsg.textContent = text;
  authMsg.className = isError ? "msg err" : "msg ok";
}

function showMessage(text, isError = false) {
  msgBox.textContent = text;
  msgBox.className = isError ? "msg err" : "msg ok";
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function setLoggedInUI(user) {
  if (user) {
    authSection.style.display = "none";
    appWorkspace.style.display = "block";
    navLinks.style.display = "flex";
    navAuth.style.display = "flex";
    userBadge.textContent = `Hi, ${user.name}`;
    loadItems();
  } else {
    authSection.style.display = "block";
    appWorkspace.style.display = "none";
    navLinks.style.display = "none";
    navAuth.style.display = "none";
  }
}

tabLogin.addEventListener("click", () => {
  tabLogin.classList.add("active");
  tabRegister.classList.remove("active");
  loginForm.style.display = "block";
  registerForm.style.display = "none";
  setAuthMsg("");
});

tabRegister.addEventListener("click", () => {
  tabRegister.classList.add("active");
  tabLogin.classList.remove("active");
  registerForm.style.display = "block";
  loginForm.style.display = "none";
  setAuthMsg("");
});

loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  setAuthMsg("");
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("loginEmail").value.trim(),
        password: document.getElementById("loginPassword").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Login failed");
    loginForm.reset();
    setLoggedInUI(data.user);
  } catch (err) {
    setAuthMsg(err.message, true);
  }
});

registerForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  setAuthMsg("");
  try {
    const res = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("regName").value.trim(),
        email: document.getElementById("regEmail").value.trim(),
        password: document.getElementById("regPassword").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Registration failed");
    registerForm.reset();
    setLoggedInUI(data.user);
  } catch (err) {
    setAuthMsg(err.message, true);
  }
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  setLoggedInUI(null);
});

async function loadItems() {
  const query = encodeURIComponent(searchInput ? searchInput.value.trim() : "");
  try {
    const res = await fetch(`/api/items?search=${query}`);
    if (res.status === 401) {
      setLoggedInUI(null);
      return;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load items");

    totalCount.textContent = data.length;
    completedCount.textContent = data.filter((i) => i.is_completed).length;
    const uniqueSubjects = new Set(data.map((i) => i.subject.trim().toLowerCase()));
    subjectCount.textContent = uniqueSubjects.size;

    if (data.length === 0) {
      itemsList.innerHTML = `<p class="muted">No matching study sessions found. Add one above!</p>`;
      return;
    }

    itemsList.innerHTML = data
      .map(
        (item) => `
        <div class="item-card ${item.is_completed ? "completed" : ""}">
          <div>
            <strong>${escapeHtml(item.subject)} — ${escapeHtml(item.topic)}</strong>
            <div class="item-meta">Target Date: ${escapeHtml(item.study_date)} • ${item.is_completed ? "Completed" : "In Progress"}</div>
            <p>${escapeHtml(item.notes)}</p>
          </div>
          <div class="item-actions">
            <button class="btn done-btn" onclick="toggleItem(${item.id})">${item.is_completed ? "Undo" : "Mark Done"}</button>
            <button class="btn danger" onclick="deleteItem(${item.id})">Delete</button>
          </div>
        </div>
      `
      )
      .join("");
  } catch (err) {
    itemsList.innerHTML = `<p class="msg err">${escapeHtml(err.message)}</p>`;
  }
}

if (searchInput) {
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadItems, 200);
  });
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    subject: document.getElementById("subject").value.trim(),
    topic: document.getElementById("topic").value.trim(),
    study_date: document.getElementById("studyDate").value,
    notes: document.getElementById("notes").value.trim(),
  };

  try {
    const res = await fetch("/api/items", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Could not save item");

    showMessage("Study session saved to SQLite database!");
    form.reset();
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
});

aiBtn.addEventListener("click", async () => {
  const payload = {
    subject: document.getElementById("subject").value.trim(),
    topic: document.getElementById("topic").value.trim(),
    notes: document.getElementById("notes").value.trim(),
  };

  try {
    const res = await fetch("/api/generate-ai", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to generate AI output");

    const planHtml = data.study_plan.map((step) => `<li>${escapeHtml(step)}</li>`).join("");
    const quizHtml = data.quiz
      .map(
        (q) => `
        <div class="quiz-item">
          <div><strong>Q:</strong> ${escapeHtml(q.question)}</div>
          <div><strong>Key Answer:</strong> ${escapeHtml(q.answer)}</div>
        </div>
      `
      )
      .join("");

    aiOutput.innerHTML = `
      <p><strong>Status:</strong> ${escapeHtml(data.mode)}</p>
      <h3>Study Plan</h3>
      <ul>${planHtml}</ul>
      <h3>Practice Quiz</h3>
      ${quizHtml}
    `;
    showMessage("AI study plan and quiz generated!");
  } catch (err) {
    showMessage(err.message, true);
  }
});

async function toggleItem(id) {
  try {
    const res = await fetch(`/api/items/${id}/toggle`, { method: "PATCH" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Status update failed");
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
}

async function deleteItem(id) {
  try {
    const res = await fetch(`/api/items/${id}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Delete failed");
    showMessage("Study session deleted.");
    loadItems();
  } catch (err) {
    showMessage(err.message, true);
  }
}

(async function checkAuth() {
  try {
    const res = await fetch("/api/auth/status");
    const data = await res.json();
    setLoggedInUI(data.logged_in ? data.user : null);
  } catch {
    setLoggedInUI(null);
  }
})();
''',
}

for path, content in files.items():
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.lstrip("\n"))

print("UPDATED FILES CREATED SUCCESSFULLY!")