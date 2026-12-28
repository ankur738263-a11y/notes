import json
import os
import secrets
import sqlite3
from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "notes.db")
LOGIN_JSON_PATH = os.path.join(BASE_DIR, "login.json")
NOTES_JSON_PATH = os.path.join(BASE_DIR, "notes.json")

# Auth backend: "db" for SQLite (notes.db), "json" for login.json
AUTH_BACKEND = os.environ.get("NOTES_AUTH_BACKEND", "db")

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)


def connect_sql():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect_sql() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS login (
                ID INTEGER PRIMARY KEY AUTOINCREMENT,
                username VARCHAR(50) NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def open_json(path):
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)


def register_user(username, password):
    password_hash = generate_password_hash(password)

    if AUTH_BACKEND == "json":
        users = open_json(LOGIN_JSON_PATH)
        if any(user.get("username") == username for user in users):
            return False
        users.append({"username": username, "password": password_hash})
        save_json(LOGIN_JSON_PATH, users)
        return True

    init_db()
    try:
        with connect_sql() as conn:
            conn.execute(
                "INSERT INTO login (username, password_hash) VALUES (?, ?)",
                (username, password_hash),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def verify_user(username, password):
    if AUTH_BACKEND == "json":
        users = open_json(LOGIN_JSON_PATH)
        for user in users:
            if user.get("username") == username:
                stored_hash = user.get("password", "")
                return bool(stored_hash) and check_password_hash(stored_hash, password)
        return False

    init_db()
    with connect_sql() as conn:
        row = conn.execute(
            "SELECT password_hash FROM login WHERE username = ?",
            (username,),
        ).fetchone()
    if not row:
        return False
    return check_password_hash(row["password_hash"], password)


@app.route("/", methods=["GET", "POST"])
def home():
    if "user" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        if len(username) < 3:
            return render_template(
                "register.html",
                error="Username must be at least 3 characters",
            ), 400

        if not password:
            return render_template(
                "register.html",
                error="Password is required",
            ), 400

        if not register_user(username, password):
            return render_template(
                "register.html",
                error="Username already exists",
            ), 409

        session["user"] = username
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        if verify_user(username, password):
            session["user"] = username
            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid username or password",
        ), 401

    return render_template("login.html")


@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))

    return render_template("dashboard.html", username=session["user"])


@app.route("/create-note", methods=["GET", "POST"])
def createnote():
    if request.method == "POST":
        if "user" not in session:
            return jsonify({"error": "Authentication required"}), 401

        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip()
        content = (data.get("content") or "").strip()

        if not title or not content:
            return jsonify({"error": "Title and content are required"}), 400

        username = session["user"]
        posts = open_json(NOTES_JSON_PATH)

        user_entry = next(
            (user for user in posts if user.get("username") == username),
            None,
        )

        if user_entry is not None:
            if any(note.get("title") == title for note in user_entry["content"]):
                return jsonify({"error": "A note with this title already exists"}), 409
            user_entry["content"].append({"title": title, "content": content})
        else:
            posts.append(
                {
                    "username": username,
                    "content": [{"title": title, "content": content}],
                }
            )

        save_json(NOTES_JSON_PATH, posts)
        return jsonify({"message": "Successfully added"}), 201

    if "user" not in session:
        return redirect(url_for("login"))

    return render_template("create.html")


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))


@app.route("/allnotes")
def allnotes():
    if "user" not in session:
        return redirect(url_for("login"))

    username = session["user"]
    posts = open_json(NOTES_JSON_PATH)

    user_notes = []
    for user in posts:
        if user.get("username") == username:
            user_notes = list(user.get("content", []))
            break

    query = (request.args.get("q") or "").strip()
    scope = request.args.get("scope", "all")
    if scope not in ("all", "title", "content"):
        scope = "all"
    sort_order = request.args.get("sort", "default")
    if sort_order not in ("default", "az", "za"):
        sort_order = "default"

    total_notes = len(user_notes)

    if query:
        q_lower = query.lower()
        filtered_notes = []
        for note in user_notes:
            title_match = q_lower in (note.get("title") or "").lower()
            content_match = q_lower in (note.get("content") or "").lower()
            if (
                (scope == "all" and (title_match or content_match))
                or (scope == "title" and title_match)
                or (scope == "content" and content_match)
            ):
                filtered_notes.append(note)
        user_notes = filtered_notes

    if sort_order == "az":
        user_notes.sort(key=lambda note: (note.get("title") or "").lower())
    elif sort_order == "za":
        user_notes.sort(key=lambda note: (note.get("title") or "").lower(), reverse=True)

    return render_template(
        "allnotes.html",
        username=username,
        notes=user_notes,
        total_notes=total_notes,
        query=query,
        scope=scope,
        sort_order=sort_order,
    )


@app.route("/delpost", methods=["POST"])
def delpost():
    if "user" not in session:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    title = data.get("title")
    if not isinstance(title, str) or not title:
        return jsonify({"error": "Note title is required"}), 400

    username = session["user"]
    posts = open_json(NOTES_JSON_PATH)

    for user in posts:
        if user.get("username") == username:
            for note in user.get("content", []):
                if note.get("title") == title:
                    user["content"].remove(note)
                    save_json(NOTES_JSON_PATH, posts)
                    return jsonify({"message": "Note deleted"})

    return jsonify({"error": "Note not found"}), 404


@app.route("/editpost", methods=["POST"])
def epost():
    if "user" not in session:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    title = data.get("title")
    content = data.get("content")
    if not isinstance(title, str) or not title or not isinstance(content, str):
        return jsonify({"error": "Title and content are required"}), 400

    content = content.strip()
    if not content:
        return jsonify({"error": "Content cannot be empty"}), 400

    username = session["user"]
    posts = open_json(NOTES_JSON_PATH)

    for user in posts:
        if user.get("username") == username:
            for note in user.get("content", []):
                if note.get("title") == title:
                    note["content"] = content
                    save_json(NOTES_JSON_PATH, posts)
                    return jsonify({"message": "Note updated", "content": content})

    return jsonify({"error": "Note not found"}), 404


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")