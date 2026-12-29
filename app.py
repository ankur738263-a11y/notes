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

# Auth backend: "db" for SQLite (notes.db), "json" for login.json
# Notes are always stored in SQLite (notes.db).
AUTH_BACKEND = os.environ.get("NOTES_AUTH_BACKEND", "db")

DEFAULT_CATEGORIES = ("Personal", "Work", "Study", "Ideas")
UNCATEGORIZED_VALUE = "__uncategorized__"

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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(username, title)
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


def normalize_category(raw):
    if not isinstance(raw, str):
        return ""
    cleaned = " ".join(raw.split())
    return cleaned[:40]


def parse_note_id(raw):
    if isinstance(raw, bool):
        return None
    try:
        note_id = int(raw)
        return note_id if note_id > 0 else None
    except (TypeError, ValueError):
        return None


def row_to_note(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "content": row["content"],
        "category": row["category"] or "",
        "pinned": bool(row["pinned"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_user_categories(username):
    init_db()
    with connect_sql() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT category
            FROM notes
            WHERE username = ? AND category != ''
            ORDER BY LOWER(category), category
            """,
            (username,),
        ).fetchall()
    return [row["category"] for row in rows]


def get_suggested_categories(user_categories):
    seen = set()
    suggestions = []
    for cat in list(user_categories) + list(DEFAULT_CATEGORIES):
        key = cat.lower()
        if key not in seen:
            seen.add(key)
            suggestions.append(cat)
    return suggestions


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

    username = session["user"]
    init_db()
    with connect_sql() as conn:
        total_notes, pinned_count = conn.execute(
            """
            SELECT COUNT(*), COALESCE(SUM(CASE WHEN pinned = 1 THEN 1 ELSE 0 END), 0)
            FROM notes
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

        category_rows = conn.execute(
            """
            SELECT category, COUNT(*) AS count
            FROM notes
            WHERE username = ? AND category != ''
            GROUP BY LOWER(category)
            ORDER BY count DESC, LOWER(category) ASC
            """,
            (username,),
        ).fetchall()

        recent_rows = conn.execute(
            """
            SELECT *
            FROM notes
            WHERE username = ?
            ORDER BY pinned DESC, updated_at DESC, id DESC
            LIMIT 4
            """,
            (username,),
        ).fetchall()

    categories = [{"name": row["category"], "count": row["count"]} for row in category_rows]
    recent_notes = [row_to_note(row) for row in recent_rows]

    return render_template(
        "dashboard.html",
        username=username,
        total_notes=total_notes,
        pinned_count=pinned_count,
        category_count=len(categories),
        categories=categories,
        recent_notes=recent_notes,
    )


@app.route("/create-note", methods=["GET", "POST"])
def createnote():
    if request.method == "POST":
        if "user" not in session:
            return jsonify({"error": "Authentication required"}), 401

        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip() if isinstance(data.get("title"), str) else ""
        content = (data.get("content") or "").strip() if isinstance(data.get("content"), str) else ""
        category = normalize_category(data.get("category", ""))
        pinned = 1 if data.get("pinned") else 0

        if not title or not content:
            return jsonify({"error": "Title and content are required"}), 400

        username = session["user"]
        init_db()
        try:
            with connect_sql() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO notes (username, title, content, category, pinned)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (username, title, content, category, pinned),
                )
                row = conn.execute(
                    "SELECT * FROM notes WHERE id = ?",
                    (cur.lastrowid,),
                ).fetchone()
        except sqlite3.IntegrityError:
            return jsonify({"error": "A note with this title already exists"}), 409

        return jsonify({"message": "Successfully added", "note": row_to_note(row)}), 201

    if "user" not in session:
        return redirect(url_for("login"))

    categories = get_user_categories(session["user"])
    return render_template(
        "create.html",
        suggested_categories=get_suggested_categories(categories),
    )


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))


@app.route("/allnotes")
def allnotes():
    if "user" not in session:
        return redirect(url_for("login"))

    username = session["user"]
    query = (request.args.get("q") or "").strip()
    scope = request.args.get("scope", "all")
    if scope not in ("all", "title", "content"):
        scope = "all"

    selected_category = (request.args.get("category") or "").strip()
    pinned_only = request.args.get("pinned") == "1"

    sort_order = request.args.get("sort", "default")
    if sort_order not in ("default", "updated", "oldest", "az", "za"):
        sort_order = "default"

    order_clauses = {
        "default": "pinned DESC, id DESC",
        "updated": "pinned DESC, updated_at DESC, id DESC",
        "oldest": "pinned DESC, id ASC",
        "az": "pinned DESC, LOWER(title) ASC, id DESC",
        "za": "pinned DESC, LOWER(title) DESC, id DESC",
    }

    init_db()
    with connect_sql() as conn:
        total_notes = conn.execute(
            "SELECT COUNT(*) FROM notes WHERE username = ?",
            (username,),
        ).fetchone()[0]

        where_clauses = ["username = ?"]
        params = [username]

        if query:
            like_value = f"%{query}%"
            if scope == "title":
                where_clauses.append("title LIKE ?")
                params.append(like_value)
            elif scope == "content":
                where_clauses.append("content LIKE ?")
                params.append(like_value)
            else:
                where_clauses.append("(title LIKE ? OR content LIKE ? OR category LIKE ?)")
                params.extend([like_value, like_value, like_value])

        if selected_category == UNCATEGORIZED_VALUE:
            where_clauses.append("category = ''")
        elif selected_category:
            where_clauses.append("LOWER(category) = LOWER(?)")
            params.append(selected_category)

        if pinned_only:
            where_clauses.append("pinned = 1")

        sql = (
            f"SELECT * FROM notes WHERE {' AND '.join(where_clauses)} "
            f"ORDER BY {order_clauses[sort_order]}"
        )
        rows = conn.execute(sql, params).fetchall()

    user_notes = [row_to_note(row) for row in rows]
    categories = get_user_categories(username)

    return render_template(
        "allnotes.html",
        username=username,
        notes=user_notes,
        total_notes=total_notes,
        categories=categories,
        suggested_categories=get_suggested_categories(categories),
        uncategorized_value=UNCATEGORIZED_VALUE,
        query=query,
        scope=scope,
        selected_category=selected_category,
        pinned_only=pinned_only,
        sort_order=sort_order,
    )


@app.route("/delpost", methods=["POST"])
def delpost():
    if "user" not in session:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    note_id = parse_note_id(data.get("id"))
    if note_id is None:
        return jsonify({"error": "Valid note id is required"}), 400

    init_db()
    with connect_sql() as conn:
        cur = conn.execute(
            "DELETE FROM notes WHERE id = ? AND username = ?",
            (note_id, session["user"]),
        )
    if cur.rowcount == 0:
        return jsonify({"error": "Note not found"}), 404

    return jsonify({"message": "Note deleted"})


@app.route("/editpost", methods=["POST"])
def epost():
    if "user" not in session:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    note_id = parse_note_id(data.get("id"))
    content = data.get("content")
    if note_id is None or not isinstance(content, str):
        return jsonify({"error": "Valid note id and content are required"}), 400

    content = content.strip()
    if not content:
        return jsonify({"error": "Content cannot be empty"}), 400

    username = session["user"]
    init_db()
    with connect_sql() as conn:
        existing = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND username = ?",
            (note_id, username),
        ).fetchone()
        if not existing:
            return jsonify({"error": "Note not found"}), 404

        title = existing["title"]
        if "title" in data:
            raw_title = data.get("title")
            if not isinstance(raw_title, str) or not raw_title.strip():
                return jsonify({"error": "Title cannot be empty"}), 400
            title = raw_title.strip()

        category = (
            normalize_category(data.get("category"))
            if "category" in data
            else existing["category"]
        )

        try:
            conn.execute(
                """
                UPDATE notes
                SET title = ?, content = ?, category = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND username = ?
                """,
                (title, content, category, note_id, username),
            )
        except sqlite3.IntegrityError:
            return jsonify({"error": "Another note already has this title"}), 409

        updated = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND username = ?",
            (note_id, username),
        ).fetchone()

    return jsonify({"message": "Note updated", "note": row_to_note(updated)})


@app.route("/toggle-pin", methods=["POST"])
def toggle_pin():
    if "user" not in session:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    note_id = parse_note_id(data.get("id"))
    if note_id is None:
        return jsonify({"error": "Valid note id is required"}), 400

    username = session["user"]
    init_db()
    with connect_sql() as conn:
        cur = conn.execute(
            """
            UPDATE notes
            SET pinned = CASE WHEN pinned = 1 THEN 0 ELSE 1 END
            WHERE id = ? AND username = ?
            """,
            (note_id, username),
        )
        if cur.rowcount == 0:
            return jsonify({"error": "Note not found"}), 404

        row = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND username = ?",
            (note_id, username),
        ).fetchone()

    note = row_to_note(row)
    return jsonify(
        {
            "message": "Note pinned" if note["pinned"] else "Note unpinned",
            "note": note,
        }
    )


if __name__ == "__main__":
    init_db()
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")